"""Service Utilisateurs : gère les comptes et les véhicules (voiture / moto).

Ce fichier assemble seulement l'application : les endpoints REST sont dans `routes/`,
l'API gRPC dans `grpc_server.py`, la logique métier dans `services/` et les tables
dans `models.py`.
"""
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src import config
from src.db import create_tables
from src.errors import register_error_handlers
from src.grpc_server import start_server
from src.routes import auth, health, users, vehicles
from src.services import accounts, outbox

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    accounts.create_admin()
    server, _ = start_server(config.GRPC_PORT)
    stop_event = threading.Event()
    threading.Thread(target=outbox.publish_forever, args=(stop_event,), daemon=True).start()
    yield
    stop_event.set()
    server.stop(grace=2).wait()


app = FastAPI(title="User Service", version="3.0.3", lifespan=lifespan)

register_error_handlers(app)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(vehicles.router)
