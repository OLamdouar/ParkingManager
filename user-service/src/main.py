"""Service Utilisateurs : gère les comptes et les véhicules (voiture / moto).

Ce fichier assemble seulement l'application : les endpoints sont dans `routes/`,
la logique métier dans `services/` et les données dans `store.py`.
"""
from fastapi import FastAPI

from src.errors import register_error_handlers
from src.routes import health, users, vehicles

app = FastAPI(title="User Service", version="1.1.0")

register_error_handlers(app)
app.include_router(health.router)
app.include_router(users.router)
app.include_router(vehicles.router)
