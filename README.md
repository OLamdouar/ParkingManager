# ParkingManager

Gestion de parkings (voiture / moto) en microservices : Python 3.12, FastAPI, Redis.

```
navigateur ──► gateway nginx :8080
                 ├── /       ──► frontend (React)
                 └── /api/   ──► REST
                       ├── user-service ─────────► user-db
                       │     └── événements ──► redis ──► parking-service
                       ├── parking-service ──────► parking-db
                       │     ├── gRPC ──► user-service
                       │     └── événements ──► redis ──► notification-service
                       └── notification-service ─► notification-db
```

| Service | Port sur la machine | Rôle |
|---|---|---|
| `gateway` (nginx) | 8080 | Point d'entrée unique : application et API |
| `frontend` (React, Vite) | par la gateway | Interface web, adaptée au mobile |
| `parking-service` | 8000 | Parkings, places et réservations |
| `user-service` | 8001 (REST), 50051 (gRPC) | Utilisateurs et véhicules |
| `notification-service` | 8002 | Notifications créées à partir des événements Redis |
| `user-db`, `parking-db`, `notification-db` | 5433, 5434, 5435 | Une base PostgreSQL par service |
| `redis` | 6379 | Événements entre les services (Streams) |

Pour le détail (échanges entre services, routes, tables, pannes et limites connues), voir
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), en anglais.

## Développer avec Docker Compose

```bash
docker compose up --build          # tout démarrer
docker compose logs -f parking-service
docker compose down                # tout arrêter, en gardant les données
docker compose down -v             # tout arrêter et EFFACER les bases
```

- Application : http://localhost:8080
- API : http://localhost:8080/api (ex. http://localhost:8080/api/parkings)
- Documentation interactive : `/docs` sur le port de chaque service, ex. http://localhost:8000/docs
- Une modification dans un dossier `src/` est prise en compte sans reconstruire l'image.
- Après un changement de dépendances (`requirements.txt`, `package.json`), relancer avec `--build`.
- Les tables sont créées au démarrage. Une nouvelle colonne dans une table existante doit être ajoutée à
  la main (voir `UPGRADES` dans `notification-service/src/db.py`).
- Tester depuis un téléphone du même réseau Wi-Fi : démarrer avec `GATEWAY_HOST=0.0.0.0`, puis
  ouvrir `http://<adresse IP de l'ordinateur>:8080`.
- Si un port est déjà pris : `GATEWAY_PORT`, `PARKING_SERVICE_PORT`, `USER_SERVICE_PORT`,
  `USER_SERVICE_GRPC_PORT`, `NOTIFICATION_SERVICE_PORT`, `REDIS_PORT`, `USER_DB_PORT`,
  `PARKING_DB_PORT` ou `NOTIFICATION_DB_PORT` (variables d'environnement ou fichier `.env`).

## Déployer sur Kubernetes (Docker Desktop)

Prérequis : Kubernetes activé dans Docker Desktop (Settings > Kubernetes) et le port 80 libre.

```bash
# 1. Une seule fois : installer le contrôleur NGINX Ingress
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/controller-v1.15.1/deploy/static/provider/cloud/deploy.yaml
kubectl -n ingress-nginx rollout status deploy/ingress-nginx-controller

# 2. Construire les images (la version est dans k8s/kustomization.yaml)
docker build -t user-service:2.4.0 user-service
docker build -t parking-service:2.4.0 parking-service
docker build -t notification-service:2.4.0 notification-service
docker build -t frontend:2.4.0 --target production frontend

# 3. Déployer
kubectl apply -k k8s
kubectl -n parking-manager get pods
```

L'application est sur http://localhost (API : http://localhost/api). Juste après le déploiement,
l'API peut répondre 503 pendant quelques secondes.

| Composant | Type | Pods | Pourquoi |
|---|---|---|---|
| `frontend` et les trois services | Deployment | 2 | Sans état : les données sont dans les bases |
| `user-db`, `parking-db`, `notification-db` | StatefulSet + volume | 1 | Les données survivent à la suppression du pod |
| `redis` | Deployment + volume | 1 | Les événements en attente survivent à la suppression du pod |
| `api-gateway`, `frontend-gateway` | Ingress | | Mêmes routes que la gateway de Docker Compose |

- Publier une nouvelle version : construire les images avec un nouveau tag, changer `newTag` dans
  `k8s/kustomization.yaml`, puis relancer `kubectl apply -k k8s`. Les pods sont remplacés un par un.
- Les images sont cherchées d'abord sur la machine, puis sur Docker Hub.
- Les images construites par GitHub Actions sont publiées sur Docker Hub à chaque tag de version. Pour
  les utiliser, ajouter `newName: <compte>/<image>` sous chaque image de `k8s/kustomization.yaml`.
- Tout supprimer, **bases comprises** : `kubectl delete -k k8s`

Pas encore fait : la sécurité (RBAC, NetworkPolicy, HTTPS). Les mots de passe des bases sont ceux
du développement, et n'importe quel pod peut joindre n'importe quelle base. `ingress-nginx` n'est plus
maintenu depuis mars 2026 : il convient à une démonstration locale, pas à une mise en production.

## Une base de données par service

Chaque service est seul propriétaire de ses données :

- Chaque base est sur un réseau Docker privé : `user-service` ne peut pas joindre `parking-db`.
- Pour lire les données d'un autre service, il faut passer par son API (gRPC) ou ses événements.
- Il n'y a pas de clé étrangère entre deux bases. Une réservation garde `user_id`, `vehicle_id`
  et une copie de la plaque, vérifiés par gRPC au moment de réserver.
- Une panne reste isolée : sans `parking-db`, les parkings répondent 503 mais les utilisateurs
  et les notifications fonctionnent toujours.

Supprimer un utilisateur ou un véhicule annule ses réservations : le service Utilisateurs publie un
événement, et le service Parkings réagit.

## Communication entre les services

- **Navigateur → services** : REST, à travers la gateway nginx (`gateway/nginx.conf`).
- **parking-service → user-service** : gRPC, pour vérifier l'utilisateur et son véhicule avant
  une réservation. L'adresse est dans `USER_SERVICE_GRPC_ADDR`.
- **parking-service → notification-service** et **user-service → parking-service** : événements
  Redis Streams. Une réservation réussit donc même si les notifications sont arrêtées.

Aucun événement n'est perdu : il est enregistré dans la base avec la modification qu'il annonce, puis
envoyé à Redis, qui le garde jusqu'à ce qu'il soit traité.

Le contrat gRPC est dans `proto/`. Après une modification, régénérer le code puis le commiter :

```bash
pip install -r user-service/requirements-dev.txt
python scripts/generate_protos.py
```

## Structure d'un service

```
src/
  main.py       assemble l'application
  routes/       endpoints HTTP
  services/     logique métier
  clients/      appels aux autres systèmes (gRPC, Redis)
  generated/    code gRPC généré, ne pas modifier (parking-service et user-service)
  grpc_server.py  serveur gRPC (user-service seulement)
  schemas.py    modèles Pydantic
  models.py     tables de la base
  db.py         connexion à PostgreSQL
  errors.py     erreurs métier et leur code HTTP
  config.py     variables d'environnement
tests/
```

## Tests

Les tests Python utilisent un vrai PostgreSQL, dans des bases séparées (`..._test`), et un vrai Redis :

```bash
docker compose up -d user-db parking-db notification-db redis
cd parking-service                 # ou user-service, notification-service
pip install -r requirements-dev.txt
pytest
```

Frontend :

```bash
cd frontend
npm install
npm test
npm run build                      # vérifie aussi les types
```

Pannes : ce script arrête chaque composant à tour de rôle et vérifie qu'aucun événement n'est perdu.

```bash
docker compose up -d --build --wait
python scripts/failure_test.py
```

## Intégration continue

GitHub Actions (`.github/workflows/ci.yml`) lance à chaque push sur `main` et à chaque pull request :
les tests Python et frontend, la vérification des fichiers Kubernetes, puis la construction des images.

Un tag de version (ex. `v2.4.0`) publie aussi les images sur Docker Hub, avec ce numéro et `latest`.
Il faut pour cela la variable `DOCKERHUB_USERNAME` et le secret `DOCKERHUB_TOKEN` dans les paramètres
du dépôt (Settings > Secrets and variables > Actions). Sans eux, les images sont seulement construites.
