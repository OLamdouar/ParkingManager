# ParkingManager

Gestion de parkings (voiture / moto) en microservices : Python 3.12, FastAPI, Redis.

```
navigateur ──► gateway nginx :8080
                 ├── /       ──► frontend (React)
                 └── /api/   ──► REST
                       ├── user-service ─────────► user-db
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
| `redis` | 6379 | Bus d'événements (Pub/Sub) |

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
- Les tables sont créées au démarrage, mais une table existante n'est jamais modifiée : après un
  changement de `models.py`, effacer les bases avec `docker compose down -v`.
- Tester depuis un téléphone du même réseau Wi-Fi : démarrer avec `GATEWAY_HOST=0.0.0.0`, puis
  ouvrir `http://<adresse IP de l'ordinateur>:8080`.
- Si un port est déjà pris : `GATEWAY_PORT`, `PARKING_SERVICE_PORT`, `USER_SERVICE_PORT`,
  `USER_SERVICE_GRPC_PORT`, `NOTIFICATION_SERVICE_PORT`, `REDIS_PORT`, `USER_DB_PORT`,
  `PARKING_DB_PORT` ou `NOTIFICATION_DB_PORT` (variables d'environnement ou fichier `.env`).

Les manifestes de `k8s/` correspondent à l'ancienne version (REST, données en mémoire, sans
frontend) et ne servent pas au développement pour l'instant.

## Une base de données par service

Chaque service est seul propriétaire de ses données :

- Chaque base est sur un réseau Docker privé : `user-service` ne peut pas joindre `parking-db`.
- Pour lire les données d'un autre service, il faut passer par son API (gRPC) ou ses événements.
- Il n'y a pas de clé étrangère entre deux bases. Une réservation garde `user_id`, `vehicle_id`
  et une copie de la plaque, vérifiés par gRPC au moment de réserver.
- Une panne reste isolée : sans `parking-db`, les parkings répondent 503 mais les utilisateurs
  et les notifications fonctionnent toujours.

Limite connue : supprimer un utilisateur ou un véhicule n'annule pas ses réservations, car le
service Parkings n'en est pas informé.

## Communication entre les services

- **Navigateur → services** : REST, à travers la gateway nginx (`gateway/nginx.conf`).
- **parking-service → user-service** : gRPC, pour vérifier l'utilisateur et son véhicule avant
  une réservation. L'adresse est dans `USER_SERVICE_GRPC_ADDR`.
- **parking-service → notification-service** : événements Redis. Une réservation réussit donc
  même si les notifications sont arrêtées.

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
  clients/      appels aux autres systèmes (parking-service seulement)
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

Les tests Python utilisent un vrai PostgreSQL, dans des bases séparées (`..._test`) :

```bash
docker compose up -d user-db parking-db notification-db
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
