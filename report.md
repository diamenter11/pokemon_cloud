# Rapport – Poké Scraper (EC2 → S3)

## 1) Architecture (vue simple)
```mermaid
flowchart LR
  A[Utilisateur] -->|SSH/Cloud-Init| B[EC2 - Amazon Linux/Ubuntu]
  B -->|requests/BS4 (5s delay)| C[Bulbapedia\nNational Dex page]
  B -->|boto3: PutObject| D[(S3 Bucket)]
  D -->|Public Read| E[URL publique]
```
- **Sécurité** : Rôle IAM sur EC2 avec permissions S3 minimales. Pas de clés en dur.  
- **Réseau** : sorties Internet nécessaires depuis EC2.

## 2) Choix techniques
- **Respect robots.txt** : lecture de `Crawl-delay: 5` et temporisation avant chaque requête au domaine Bulbapedia.
- **Parsing** : BeautifulSoup; on détecte les sections “Generation I…IX”, puis on extrait toutes les balises `<img>` des tableaux associés. Les URLs *thumbnail* de Bulbagarden sont converties en URLs d’originaux quand possible.
- **Robustesse** : retries exponentiels sur téléchargements; gestion des erreurs S3 (`ClientError`), logs structurés.
- **S3** : envoi via `upload_fileobj` (stream mémoire), clé `images/<categorie>/<fichier>`. `ACL=public-read` si autorisé, sinon utilisez une **bucket policy** publique.

## 3) Démonstration
- EC2 : installation, `pip install -r requirements.txt`, exécution `python3 main.py`.
- S3 : vérification visuelle dans la console que les objets existent et que les URLs sont accessibles publiquement.
- Repo : inclure ce projet, captures d’écran, et un exemple d’URL publique d’image.
