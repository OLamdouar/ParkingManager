"""Service Notifications : reçoit les événements du service Parkings via Redis.

Il s'abonne aux canaux `reservation.*` (Redis Pub/Sub), transforme chaque
événement en notification lisible, la journalise et la garde en mémoire.
Les notifications sont consultables avec GET /notifications.
"""
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import Callable, Optional

import redis
from fastapi import FastAPI, Query
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")
logger = logging.getLogger("notification")

# Dans Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
EVENT_PATTERN = "reservation.*"  # tous les événements de réservation
RECONNECT_DELAY = float(os.getenv("RECONNECT_DELAY", "2"))
MAX_NOTIFICATIONS = 1000


class Notification(BaseModel):
    id: int
    event: str
    user_id: Optional[int] = None
    message: str
    timestamp: Optional[str] = None
    data: dict


notifications: list[Notification] = []
_lock = threading.Lock()
_next_id = 1


def build_message(event: str, data: dict) -> str:
    where = f"place {data.get('spot_number')} ({data.get('vehicle_type')}) du parking « {data.get('parking_name')} »"
    plate = data.get("plate")
    rid = data.get("reservation_id")
    if event == "reservation.created":
        return f"Réservation n°{rid} confirmée : {where} pour le véhicule {plate}."
    if event == "reservation.cancelled":
        return f"Réservation n°{rid} annulée : {where} (véhicule {plate}) est de nouveau libre."
    return f"Événement {event} reçu."


def handle_event(channel: str, raw: str) -> Optional[Notification]:
    """Transforme un message Redis en notification. Ignore les messages invalides."""
    global _next_id
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("le message n'est pas un objet JSON")
    except ValueError as exc:
        logger.warning("Message ignoré sur %s (JSON invalide) : %s", channel, exc)
        return None
    event = data.get("event", channel)
    with _lock:
        notification = Notification(
            id=_next_id,
            event=event,
            user_id=data.get("user_id"),
            message=build_message(event, data),
            timestamp=data.get("timestamp"),
            data=data,
        )
        _next_id += 1
        notifications.append(notification)
        del notifications[:-MAX_NOTIFICATIONS]
    logger.info("NOTIFICATION [%s] → %s", event, notification.message)
    return notification


def make_client() -> redis.Redis:
    return redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_connect_timeout=2)


def listen_forever(
    stop_event: threading.Event,
    client_factory: Callable[[], redis.Redis] = make_client,
) -> None:
    """Écoute Redis en continu et se reconnecte si Redis disparaît."""
    while not stop_event.is_set():
        try:
            client = client_factory()
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            pubsub.psubscribe(EVENT_PATTERN)
            logger.info("Abonné aux événements %s sur %s", EVENT_PATTERN, REDIS_URL)
            while not stop_event.is_set():
                message = pubsub.get_message(timeout=1.0)
                if message and message.get("type") == "pmessage":
                    handle_event(message["channel"], message["data"])
        except redis.RedisError as exc:
            logger.warning("Redis indisponible (%s), nouvelle tentative dans %ss", exc, RECONNECT_DELAY)
            stop_event.wait(RECONNECT_DELAY)


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = threading.Event()
    thread = threading.Thread(target=listen_forever, args=(stop_event,), daemon=True)
    thread.start()
    yield
    stop_event.set()


app = FastAPI(title="Notification Service", version="1.0.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    """Utilisé par Docker et Kubernetes (liveness/readiness probes)."""
    return {"status": "ok"}


@app.get("/notifications", response_model=list[Notification])
def list_notifications(user_id: Optional[int] = Query(default=None)) -> list[Notification]:
    with _lock:
        result = list(notifications)
    if user_id is not None:
        result = [n for n in result if n.user_id == user_id]
    return result
