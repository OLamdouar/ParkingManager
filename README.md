# ParkingManager

Gestion de parkings (voiture / moto) en microservices : Python 3.12, FastAPI, Redis.

| Service | Port | Rôle |
|---|---|---|
| `gateway` (nginx) | 8080 | Point d'entrée unique, comme l'ingress Kubernetes |
| `parking-service` | 8000 | Parkings, places et réservations |
| `user-service` | 8001 | Utilisateurs et véhicules |
| `notification-service` | 8002 | Notifications créées à partir des événements Redis |
| `redis` | 6379 | Bus d'événements (Pub/Sub) |

## Développer avec Docker Compose

```bash
docker compose up --build          # tout démarrer
docker compose logs -f parking-service
docker compose down                # tout arrêter
```

- API : http://localhost:8080 (ex. http://localhost:8080/parkings)
- Documentation interactive : `/docs` sur le port de chaque service, ex. http://localhost:8000/docs
- Une modification dans `src/` redémarre le service concerné. **Les données sont en mémoire :
  elles sont perdues à chaque redémarrage.**
- Après un changement de `requirements.txt`, relancer avec `--build`.
- Si un port est déjà pris : `GATEWAY_PORT`, `PARKING_SERVICE_PORT`, `USER_SERVICE_PORT`,
  `NOTIFICATION_SERVICE_PORT` ou `REDIS_PORT` (variables d'environnement ou fichier `.env`).

Les manifestes de `k8s/` sont conservés mais ne servent pas au développement pour l'instant.

## Structure d'un service

```
src/
  main.py       assemble l'application
  routes/       endpoints HTTP
  services/     logique métier
  clients/      appels aux autres systèmes (parking-service seulement)
  schemas.py    modèles Pydantic
  store.py      données en mémoire
  errors.py     erreurs métier et leur code HTTP
  config.py     variables d'environnement (sauf user-service)
tests/
```

## Tests

Dans le dossier d'un service :

```bash
pip install -r requirements-dev.txt
pytest
```
