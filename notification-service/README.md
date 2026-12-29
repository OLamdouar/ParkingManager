# Notification Service

Microservice du projet de programmation distribuée. Il **reçoit les événements** publiés par le
service Parkings via Redis Streams, les transforme en notifications lisibles et les expose en REST.

Stack : Python 3.12, FastAPI, Uvicorn, Redis. Port : **8002**.

## Événements reçus

| Événement | Publié par | Quand |
|---|---|---|
| `reservation.created` | parking-service | Une place est réservée |
| `reservation.cancelled` | parking-service | Une réservation est annulée, par l'utilisateur ou à cause d'une suppression |

Le service lit le stream `reservation-events`. Ses pods forment un groupe de consommateurs : chaque
événement est traité par un seul pod, et reste dans Redis jusqu'à ce qu'il soit enregistré. Exemple :

```json
{"event_id":"0b0e5a52-7a0b-4f0e-9d7e-0f3f0f6f2f11","event":"reservation.created","timestamp":"2026-12-24T10:00:00+00:00","reservation_id":1,
 "parking_id":1,"parking_name":"Centre","spot_number":2,"user_id":1,"plate":"AB-123-CD","vehicle_type":"car"}
```

## Endpoints

| Méthode | Route | Description |
|---|---|---|
| GET | `/health` | Le service est démarré |
| GET | `/ready` | Le service et sa base répondent |
| GET | `/notifications` | Mes notifications (filtre `event`, et `user_id` pour un administrateur ; pagination `limit`, `offset`) |
| GET | `/notifications/{id}` | Détail d'une notification |

Variable d'environnement : `REDIS_URL` (défaut `redis://localhost:6379/0`, dans Kubernetes `redis://redis:6379/0`).
`DATABASE_URL` : base PostgreSQL du service (défaut : `notification-db` de Docker Compose, port 5435).
Si Redis est arrêté, le service réessaie de se connecter toutes les 2 secondes.

## Lancer en local

```bash
docker compose up -d redis notification-db     # à lancer à la racine du projet
pip install -r requirements-dev.txt
pytest
docker compose cp notification-service:/etc/jwt/public/public.pem .   # clé qui vérifie les jetons de connexion
JWT_PUBLIC_KEY_FILE=public.pem uvicorn src.main:app --reload --port 8002
```

Tester les événements à la main avec Redis :

```bash
docker compose exec redis redis-cli XADD reservation-events '*' payload '{"event":"reservation.created","reservation_id":1,"parking_name":"Centre","spot_number":1,"vehicle_type":"car","plate":"AB-123-CD","user_id":1}'
docker compose logs --tail 5 notification-service
```

## Docker

```bash
docker build -t notification-service .
```

Les images publiées sur Docker Hub sont construites par GitHub Actions à chaque version (voir le README principal).
