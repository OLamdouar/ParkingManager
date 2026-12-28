"""Service Parkings : gère les parkings, leurs places (voiture / moto) et les réservations.

Ce fichier assemble seulement l'application : les endpoints sont dans `routes/`,
la logique métier dans `services/`, les appels aux autres systèmes (service
Utilisateurs, Redis) dans `clients/` et les données dans `store.py`.
"""
import logging

from fastapi import FastAPI

from src.errors import register_error_handlers
from src.routes import health, parkings, reservations, spots

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")

app = FastAPI(title="Parking Service", version="1.2.0")

register_error_handlers(app)
app.include_router(health.router)
app.include_router(parkings.router)
app.include_router(spots.router)
app.include_router(reservations.router)
