# Poké Scraper (Bulbapedia → S3)

## Objectif
Scraper les images listées sur la page **National Pokédex** de Bulbapedia et les pousser automatiquement dans un bucket **S3** sous `images/<categorie>/` (catégorie = génération).

## ⚠️ Respect des règles
- Le fichier `robots.txt` de Bulbapedia annonce `Crawl-delay: 5`. Le script respecte ce délai.
- Usage **éducatif** uniquement. Ne republiez pas massivement les ressources.

## Pré-requis côté AWS
1. **S3** : créer un bucket (ex: `poke-scraper-<votre-nom>`).  
2. **Sécurité publique (exigée par le TP)** :
   - Sur ce *bucket*, désactivez le `Block Public Access` au **niveau du bucket uniquement** (laissez-le activé au niveau du compte). 
   - Ajoutez une *bucket policy* publique en lecture (exemple dans `policies/bucket-policy-public.json`).
3. **IAM** : créez un rôle IAM **pour EC2** avec la politique minimisée (exemple dans `policies/iam-policy-ec2-s3.json`) et attachez-le à l’instance EC2.
4. **EC2** : créez une instance (Amazon Linux 2 ou Ubuntu), groupe de sécurité avec sortie Internet.

## Déploiement rapide sur EC2
```bash
# Amazon Linux 2
sudo yum update -y || sudo apt-get update -y
sudo yum install -y python3-pip git || sudo apt-get install -y python3-pip git

# Récupérer le projet
git clone <votre-repo> && cd poke-scraper-aws  # ou scp des fichiers fournis
pip3 install -r requirements.txt

# Variables d'env
export BUCKET_NAME="poke-scraper-<votre-nom>"
export AWS_REGION="eu-west-3"
export S3_PREFIX="images"
export USER_AGENT="PokeScraper-TP/1.0 (+contact)"

# Lancer
python3 main.py
```

> **Astuce**: utilisez un **rôle IAM** sur l’EC2 (pas de clés en dur). Sinon, configurez `aws configure` (profil) *temporairement*.

## Organisation S3
Les images sont envoyées vers `images/geni/`, `images/genii/`, etc. Les URL publiques ressemblent à :
```
https://<bucket>.s3.<region>.amazonaws.com/images/geni/001Bulbasaur.png
```

## Rapport (1 page)
- **Architecture** : voir `report.md` (+ diagramme Mermaid importable dans draw.io).
- **Choix techniques** : parsing des entêtes de génération, détection d’images, retries & délais, envoi S3.
- **Démonstration** : capture d’écran EC2 + S3 + README du repo.

---

### Sources utiles
- robots.txt Bulbapedia (crawl-delay 5s)  
- S3 Block Public Access (par défaut activé sur nouveaux buckets)  
- Méthodes `upload_file`/`upload_fileobj` Boto3
