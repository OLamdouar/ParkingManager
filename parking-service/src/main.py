"""Service Parkings : gère les parkings, leurs places (voiture / moto) et les réservations.

Ce fichier assemble seulement l'application : les endpoints sont dans `routes/`,
la logique métier dans `services/`, les appels aux autres systèmes (service
Utilisateurs, Redis) dans `clients/` et les tables dans `models.py`.
"""
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.clients.event_consumer import consume_forever
from src.db import create_tables
from src.errors import register_error_handlers
from src.routes import health, parkings, reservations, spots
from src.services import outbox, user_events
from src.services.reservations import forget_old_requests

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    forget_old_requests()
    stop_event = threading.Event()
    for target, args in (
        (outbox.publish_forever, (stop_event,)),
        (consume_forever, (stop_event, user_events.handle_event)),
    ):
        threading.Thread(target=target, args=args, daemon=True).start()
    yield
    stop_event.set()


app = FastAPI(title="Parking Service", version="2.0.0", lifespan=lifespan)

register_error_handlers(app)
app.include_router(health.router)
app.include_router(parkings.router)
app.include_router(spots.router)
app.include_router(reservations.router)
