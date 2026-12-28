"""Transforme les événements reçus en notifications lisibles."""
import json
import logging
from typing import Optional

from src import config, store
from src.errors import NotFoundError
from src.schemas import Notification

logger = logging.getLogger("notification")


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
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("le message n'est pas un objet JSON")
    except ValueError as exc:
        logger.warning("Message ignoré sur %s (JSON invalide) : %s", channel, exc)
        return None
    event = data.get("event", channel)
    with store.lock:
        notification = Notification(
            id=next(store.notification_ids),
            event=event,
            user_id=data.get("user_id"),
            message=build_message(event, data),
            timestamp=data.get("timestamp"),
            data=data,
        )
        store.notifications.append(notification)
        del store.notifications[: -config.MAX_NOTIFICATIONS]
    logger.info("NOTIFICATION [%s] → %s", event, notification.message)
    return notification


def list_notifications(
    user_id: Optional[int] = None, event: Optional[str] = None
) -> list[Notification]:
    with store.lock:
        return [
            n
            for n in store.notifications
            if (user_id is None or n.user_id == user_id)
            and (event is None or n.event == event)
        ]


def get_notification(notification_id: int) -> Notification:
    with store.lock:
        for n in store.notifications:
            if n.id == notification_id:
                return n
    raise NotFoundError("Notification introuvable")
