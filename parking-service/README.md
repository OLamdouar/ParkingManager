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
| DELETE | `/parkings/{id}` | Supprimer un parking et ses places |
| GET | `/parkings/{id}/spots` | Lister les places (filtres `vehicle_type`, `status`) |
| GET | `/parkings/{id}/availability` | Places libres / totales par type de véhicule |
| PATCH | `/spots/{id}` | Changer le statut d'une place (`free`, `occupied`, `reserved`) |

Documentation interactive : http://localhost:8000/docs

## Lancer en local (sans Docker)

```bash
python -m venv .venv
source .venv/bin/activate        
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --reload
```

## Avec Docker

```bash
docker build -t parking-service:1.0.0 .
docker run -d -p 8000:8000 --name parking parking-service:1.0.0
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
