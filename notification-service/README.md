# Notification Service

Microservice du projet de programmation distribuée. Il **reçoit les événements** publiés par le
service Parkings via Redis (Pub/Sub), les transforme en notifications lisibles et les expose en REST.

Stack : Python 3.12, FastAPI, Uvicorn, Redis. Port : **8002**.

## Événements reçus

| Canal Redis | Publié par | Quand |
|---|---|---|
| `reservation.created` | parking-service | Une place est réservée |
| `reservation.cancelled` | parking-service | Une réservation est annulée |

Le service s'abonne au motif `reservation.*`. Exemple de message :

```json
{"event":"reservation.created","timestamp":"2026-12-24T10:00:00+00:00","reservation_id":1,
 "parking_id":1,"parking_name":"Centre","spot_number":2,"user_id":1,"plate":"AB-123-CD","vehicle_type":"car"}
```

## Endpoints

| Méthode | Route | Description |
|---|---|---|
| GET | `/health` | Health check (Docker / Kubernetes) |
| GET | `/notifications` | Notifications reçues (filtres `user_id`, `event` ; pagination `limit`, `offset`) |
| GET | `/notifications/{id}` | Détail d'une notification |

Variable d'environnement : `REDIS_URL` (défaut `redis://localhost:6379/0`, dans Kubernetes `redis://redis:6379/0`).
Si Redis est arrêté, le service réessaie de se connecter toutes les 2 secondes.

## Lancer en local

```bash
docker run -d -p 6379:6379 --name redis redis:7-alpine     # Redis via Docker
pip install -r requirements-dev.txt
pytest
uvicorn src.main:app --reload --port 8002
```

Tester les événements à la main avec Redis :

```bash
docker exec -it redis redis-cli PUBLISH reservation.created '{"event":"reservation.created","reservation_id":1,"parking_name":"Centre","spot_number":1,"vehicle_type":"car","plate":"AB-123-CD","user_id":1}'
curl http://localhost:8002/notifications
```

## Docker

```bash
docker build -t notification-service:1.0.0 .
docker run -d -p 8002:8002 -e REDIS_URL=redis://host.docker.internal:6379/0 --name notifications notification-service:1.0.0
docker tag notification-service:1.0.0 krimo685/notification-service:1.0.0
docker push krimo685/notification-service:1.0.0
```
