# Parking Service

Microservice de gestion des parkings (voiture / moto) du projet de programmation distribuée.
Il gère les parkings, leurs places et la disponibilité par type de véhicule.


## Endpoints

| Méthode | Route | Description |
|---|---|---|
| GET | `/health` | Health check (Docker / Kubernetes) |
| POST | `/parkings` | Créer un parking (génère ses places) |
| GET | `/parkings` | Lister les parkings |
| GET | `/parkings/{id}` | Détail d'un parking |
| PATCH | `/parkings/{id}` | Modifier le nom ou l'adresse |
| DELETE | `/parkings/{id}` | Supprimer un parking, ses places et ses réservations |
| GET | `/parkings/{id}/spots` | Lister les places (filtres `vehicle_type`, `status`) |
| GET | `/parkings/{id}/availability` | Places libres / totales par type de véhicule |
| GET | `/spots/{id}` | Détail d'une place |
| PATCH | `/spots/{id}` | Changer le statut d'une place (`free`, `occupied`, `reserved`) ; 409 si on libère une place réservée |
| POST | `/parkings/{id}/reservations` | Réserver une place |
| GET | `/parkings/{id}/reservations` | Lister les réservations d'un parking |
| GET | `/reservations` | Lister les réservations (filtre `user_id`) |
| GET | `/reservations/{id}` | Détail d'une réservation |
| DELETE | `/reservations/{id}` | Annuler une réservation et libérer la place |

Toutes les listes acceptent `limit` et `offset` (facultatifs).

Documentation interactive : http://localhost:8000/docs

## Lancer en local (sans Docker)

```bash
docker compose up -d parking-db user-service redis     # à lancer à la racine du projet
python -m venv .venv
source .venv/bin/activate        
pip install -r requirements-dev.txt
pytest
uvicorn src.main:app --reload
```

## Avec Docker

```bash
docker build -t parking-service:1.0.0 .
docker compose up -d parking-service     # avec sa base et les services dont il dépend
curl http://localhost:8000/health
```

Exemple :

```bash
curl -X POST http://localhost:8000/parkings \
  -H "Content-Type: application/json" \
  -d '{"name":"Centre","address":"1 rue A","car_spots":10,"motorcycle_spots":5}'
curl http://localhost:8000/parkings/1/availability
```

## Publier sur Docker Hub

Remplacer `TON_USER` par ton identifiant Docker Hub.

```bash
docker login
docker tag parking-service:1.0.0 TON_USER/parking-service:1.0.0
docker tag parking-service:1.0.0 TON_USER/parking-service:latest
docker push TON_USER/parking-service:1.0.0
docker push TON_USER/parking-service:latest
```
