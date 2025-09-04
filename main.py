#!/usr/bin/env python3
"""
Poké Scraper: scrape Pokémon images from Bulbapedia National Dex list,
then upload them to S3 under images/<generation>/.
- Respects robots.txt (Crawl-delay)
- Retries + rate limiting
- No AWS keys in code: uses instance profile (IAM role) or AWS CLI/Env
"""
import os
import re
import time
import logging
import mimetypes
from io import BytesIO
from urllib.parse import urljoin, urlparse
from urllib import robotparser

import requests
from bs4 import BeautifulSoup
import boto3
from botocore.exceptions import ClientError

BULBA_URL = "https://bulbapedia.bulbagarden.net/wiki/List_of_Pok%C3%A9mon_by_National_Pok%C3%A9dex_number"
ROBOTS_URL = "https://bulbapedia.bulbagarden.net/robots.txt"

# --- Config via env vars ---
BUCKET = os.getenv("poke-scrapper")              # required
REGION = os.getenv("AWS_REGION", "eu-north-1")  # default Paris
PREFIX = os.getenv("S3_PREFIX", "images")      # root prefix
USER_AGENT = os.getenv("USER_AGENT", "PokeScraper/1.0 (+edu project)")

# Networking
TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "30"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s"
)
log = logging.getLogger("poke-scraper")

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})

def get_crawl_delay(robots_url: str, user_agent: str) -> float:
    rp = robotparser.RobotFileParser()
    rp.set_url(robots_url)
    try:
        rp.read()
    except Exception as e:
        log.warning("robots.txt read failed: %s", e)
        return 5.0  # safe default seen on Bulbapedia robots.txt
    # robotparser lacks direct crawl-delay API across all versions; quick parse:
    try:
        resp = session.get(robots_url, timeout=TIMEOUT)
        resp.raise_for_status()
        for line in resp.text.splitlines():
            if line.lower().startswith("crawl-delay"):
                try:
                    return float(line.split(":")[1].strip())
                except Exception:
                    pass
    except Exception:
        pass
    return 5.0

def sleep_respecting_delay(delay: float, last_time: list):
    now = time.time()
    elapsed = now - last_time[0]
    if elapsed < delay:
        time.sleep(delay - elapsed)
    last_time[0] = time.time()

def dethumb_bulbagarden(url: str) -> str:
    """
    Convert a Bulbagarden thumbnail URL to the original image when possible.
    Example: .../thumb/3/39/001Bulbasaur.png/1200px-001Bulbasaur.png -> .../3/39/001Bulbasaur.png
    If pattern not matched, return original url.
    """
    try:
        parsed = urlparse(url)
        if "/thumb/" in parsed.path:
            parts = parsed.path.split("/")
            i = parts.index("thumb")
            # remove 'thumb' and the last segment (e.g., '1200px-...')
            new_parts = parts[:i] + parts[i+1:-1]
            return f"{parsed.scheme}://{parsed.netloc}{'/'.join([''] + new_parts)}"
    except Exception:
        pass
    return url

def iter_generation_blocks(soup: BeautifulSoup):
    """
    Yields (generation_label, element) pairs; element is a container below the header
    where tables with Pokémon entries live.
    """
    gens = []
    for hdr in soup.select("h2, h3"):
        text = hdr.get_text(strip=True)
        if text.startswith("Generation "):
            gens.append(hdr)
    for idx, hdr in enumerate(gens):
        label = hdr.get_text(" ", strip=True)
        # content until next header
        contents = []
        node = hdr.next_sibling
        while node and node is not (gens[idx+1] if idx+1 < len(gens) else None):
            contents.append(node)
            node = node.next_sibling
        yield label, contents

def extract_images_from_block(nodes):
    urls = []
    for n in nodes:
        if getattr(n, "find_all", None):
            for img in n.find_all("img"):
                src = img.get("data-src") or img.get("src")
                if not src:
                    continue
                # make absolute
                full = urljoin(BULBA_URL, src)
                urls.append(full)
    return urls

def guess_ext_from_url(url: str) -> str:
    path = urlparse(url).path
    ext = os.path.splitext(path)[1]
    if ext:
        return ext
    return ".png"

def download_with_retries(url: str, delay: float, last_time: list) -> bytes:
    for attempt in range(1, MAX_RETRIES+1):
        try:
            sleep_respecting_delay(delay, last_time)
            resp = session.get(url, timeout=TIMEOUT, stream=True)
            resp.raise_for_status()
            return resp.content
        except Exception as e:
            log.warning("Download failed (%s) attempt %d/%d: %s", url, attempt, MAX_RETRIES, e)
            if attempt == MAX_RETRIES:
                raise
            time.sleep(min(2**attempt, 10))
    raise RuntimeError("unreachable")

def s3_client():
    return boto3.client("s3", region_name=REGION)

def upload_bytes_to_s3(data: bytes, bucket: str, key: str):
    extra = {}
    mime, _ = mimetypes.guess_type(key)
    if mime:
        extra["ContentType"] = mime
    # Make public if bucket policy/ACLs allow it
    if os.getenv("MAKE_PUBLIC", "true").lower() in {"1", "true", "yes"}:
        extra["ACL"] = "public-read"
    s3 = s3_client()
    s3.upload_fileobj(BytesIO(data), bucket, key, ExtraArgs=extra)

def main():
    if not BUCKET:
        raise SystemExit("Missing BUCKET_NAME env var")
    delay = get_crawl_delay(ROBOTS_URL, USER_AGENT)
    log.info("Using crawl-delay: %.1fs", delay)

    # Fetch page
    last = [0.0]
    sleep_respecting_delay(delay, last)
    resp = session.get(BULBA_URL, timeout=TIMEOUT)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    total_found = 0
    total_uploaded = 0
    seen = set()

    for gen_label, nodes in iter_generation_blocks(soup):
        # Create safe category name: 'Generation I' -> 'gen1'
        m = re.search(r"Generation\s+([IVX]+)", gen_label)
        category = f"gen{m.group(1).lower()}" if m else re.sub(r"\\W+", "_", gen_label.strip().lower())
        urls = extract_images_from_block(nodes)
        # dedupe by de-thumbed URL
        clean_urls = []
        for u in urls:
            u2 = dethumb_bulbagarden(u)
            if u2 not in seen:
                seen.add(u2)
                clean_urls.append(u2)

        log.info("%s: %d image URLs", gen_label, len(clean_urls))
        total_found += len(clean_urls)
        for idx, url in enumerate(clean_urls, start=1):
            try:
                data = download_with_retries(url, delay, last)
                fname = os.path.basename(urlparse(url).path) or f"image_{idx}{guess_ext_from_url(url)}"
                s3_key = f"{PREFIX}/{category}/{fname}"
                upload_bytes_to_s3(data, BUCKET, s3_key)
                total_uploaded += 1
                log.info("Uploaded %s -> s3://%s/%s", fname, BUCKET, s3_key)
            except ClientError as e:
                log.error("S3 error for %s: %s", url, e)
            except Exception as e:
                log.error("Failed for %s: %s", url, e)

    log.info("Done. Found: %d, Uploaded: %d", total_found, total_uploaded)

if __name__ == "__main__":
    main()
