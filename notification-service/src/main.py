"""Service Notifications : reçoit les événements du service Parkings via Redis.

Ce fichier assemble l'application et démarre l'écoute de Redis en arrière-plan :
les endpoints sont dans `routes/`, la logique dans `services/`.
"""
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.db import create_tables
from src.errors import register_error_handlers
from src.routes import health, notifications
from src.services.listener import consume_forever
from src.services.notifications import handle_events

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_tables()
    stop_event = threading.Event()
    threading.Thread(target=consume_forever, args=(stop_event, handle_events), daemon=True).start()
    yield
    stop_event.set()


app = FastAPI(title="Notification Service", version="3.3.2", lifespan=lifespan)

register_error_handlers(app)
app.include_router(health.router)
app.include_router(notifications.router)
