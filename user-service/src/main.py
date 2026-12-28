"""Service Utilisateurs : gère les comptes et les véhicules (voiture / moto).

Ce fichier assemble seulement l'application : les endpoints REST sont dans `routes/`,
l'API gRPC dans `grpc_server.py`, la logique métier dans `services/` et les données
dans `store.py`.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src import config
from src.errors import register_error_handlers
from src.grpc_server import start_server
from src.routes import health, users, vehicles

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    server, _ = start_server(config.GRPC_PORT)
    yield
    server.stop(grace=2).wait()


app = FastAPI(title="User Service", version="1.2.0", lifespan=lifespan)

register_error_handlers(app)
app.include_router(health.router)
app.include_router(users.router)
app.include_router(vehicles.router)
