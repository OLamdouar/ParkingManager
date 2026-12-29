# Parking Service

Microservice de gestion des parkings (voiture / moto) du projet de programmation distribuée.
Il gère les parkings, leurs places et la disponibilité par type de véhicule.


## Endpoints

| Méthode | Route | Description |
|---|---|---|
| GET | `/health` | Le service est démarré |
| GET | `/ready` | Le service et sa base répondent |
| POST | `/parkings` | Créer un parking (génère ses places) ; administrateur |
| GET | `/parkings` | Lister les parkings |
| GET | `/parkings/{id}` | Détail d'un parking |
| PATCH | `/parkings/{id}` | Modifier le nom ou l'adresse ; administrateur |
| DELETE | `/parkings/{id}` | Supprimer un parking, ses places et ses réservations ; administrateur |
| GET | `/parkings/{id}/spots` | Lister les places (filtres `vehicle_type`, `status`) |
| GET | `/parkings/{id}/availability` | Places libres / totales par type de véhicule |
| GET | `/spots/{id}` | Détail d'une place |
| PATCH | `/spots/{id}` | Changer le statut d'une place (`free`, `occupied`, `reserved`) ; 409 si on libère une place réservée ; administrateur |
| POST | `/parkings/{id}/reservations` | Réserver une place pour soi : `vehicle_id` (en-tête `Idempotency-Key` facultatif : la demande peut être répétée sans risque) |
| GET | `/parkings/{id}/reservations` | Lister les réservations d'un parking ; administrateur |
| GET | `/reservations` | Lister mes réservations (`user_id` : pour un administrateur) |
| GET | `/reservations/{id}` | Détail d'une réservation |
| DELETE | `/reservations/{id}` | Annuler une réservation et libérer la place |

Regarder les parkings est libre. Le reste demande une connexion (voir `src/auth.py`), et chacun ne voit que ses
réservations. Toutes les listes acceptent `limit` et `offset` (facultatifs).

Documentation interactive : http://localhost:8000/docs

## Lancer en local (sans Docker)

```bash
docker compose up -d parking-db user-service redis     # à lancer à la racine du projet
python -m venv .venv
source .venv/bin/activate        
pip install -r requirements-dev.txt
pytest
docker compose cp parking-service:/etc/jwt/public/public.pem .   # clé qui vérifie les jetons de connexion
JWT_PUBLIC_KEY_FILE=public.pem uvicorn src.main:app --reload
```

## Avec Docker

```bash
docker build -t parking-service:1.0.0 .
docker compose up -d parking-service     # avec sa base et les services dont il dépend
curl http://localhost:8000/health
```

Exemple :

```bash
# Se connecter : le jeton est gardé dans cookies.txt
curl -c cookies.txt -X POST http://localhost:8080/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@example.com","password":"admin-dev-only"}'
curl -b cookies.txt -X POST http://localhost:8080/api/parkings \
  -H "Content-Type: application/json" \
  -d '{"name":"Centre","address":"1 rue A","car_spots":10,"motorcycle_spots":5}'
curl http://localhost:8080/api/parkings/1/availability
```

Les images publiées sur Docker Hub sont construites par GitHub Actions à chaque version (voir le README principal).
