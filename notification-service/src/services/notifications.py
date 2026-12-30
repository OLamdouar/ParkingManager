"""Transforme les événements reçus en notifications lisibles."""
import json
import logging
import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DataError

from src.db import Session, paginate
from src.errors import NotFoundError
from src.models import NotificationRow
from src.schemas import Notification, NotificationIn

logger = logging.getLogger("notification")


REASONS = {
    "vehicle_deleted": "le véhicule a été supprimé",
    "user_deleted": "le profil a été supprimé",
    "parking_deleted": "le parking a été supprimé",
}


def build_message(event: str, data: dict) -> str:
    where = f"place {data.get('spot_number')} ({data.get('vehicle_type')}) du parking « {data.get('parking_name')} »"
    plate = data.get("plate")
    rid = data.get("reservation_id")
    if event == "reservation.created":
        return f"Réservation n°{rid} confirmée : {where} pour le véhicule {plate}."
    if event == "reservation.cancelled":
        if reason := REASONS.get(data.get("reason")):
            return f"Réservation n°{rid} annulée, car {reason} : {where} (véhicule {plate})."
        return f"Réservation n°{rid} annulée : {where} (véhicule {plate}) est de nouveau libre."
    return f"Événement {event} reçu."


def _read(raw: str) -> Optional[dict]:
    """Colonnes de la notification, ou None si le message est invalide."""
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("le message n'est pas un objet JSON")
        event = data.get("event", "inconnu")
        content = NotificationIn(
            event=event,
            user_id=data.get("user_id"),
            message=build_message(event, data),
            timestamp=data.get("timestamp"),
            data=data,
        )
        event_id = uuid.UUID(data["event_id"]) if "event_id" in data else None
        return {"event_id": event_id, **content.model_dump()}
    except (ValueError, TypeError, AttributeError) as exc:
        logger.warning("Message ignoré : %s", exc)
        return None


def _save(rows: list[dict]) -> list[Notification]:
    query = insert(NotificationRow).on_conflict_do_nothing(index_elements=["event_id"])
    try:
        with Session.begin() as db:
            saved = db.scalars(query.values(rows).returning(NotificationRow))
            return [Notification.model_validate(row) for row in saved]
    except (ValueError, DataError) as exc:  # valeur refusée par PostgreSQL : réessayer ne sert à rien
        if len(rows) == 1:
            logger.warning("Message ignoré : %s", exc)
            return []
        return [notification for row in rows for notification in _save([row])]


def handle_events(raws: list[str]) -> list[Notification]:
    """Enregistre des événements comme notifications. Ignore les messages invalides et les doublons.

    Tous en une seule transaction : la base attend le disque à chaque transaction, et un par un,
    les événements arriveraient plus vite qu'ils ne sont enregistrés.
    Si la base ne répond pas, l'erreur remonte au listener, qui réessaiera.
    """
    rows = [row for raw in raws if (row := _read(raw))]
    notifications = _save(rows) if rows else []
    for notification in notifications:
        logger.info("NOTIFICATION [%s] → %s", notification.event, notification.message)
    return notifications


def handle_event(raw: str) -> Optional[Notification]:
    return next(iter(handle_events([raw])), None)


def list_notifications(
    user_id: Optional[int] = None,
    event: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> list[Notification]:
    query = select(NotificationRow).order_by(NotificationRow.id)
    if user_id is not None:
        query = query.where(NotificationRow.user_id == user_id)
    if event is not None:
        query = query.where(NotificationRow.event == event)
    with Session() as db:
        rows = db.scalars(paginate(query, limit, offset))
        return [Notification.model_validate(row) for row in rows]


def get_notification(notification_id: int) -> Notification:
    with Session() as db:
        row = db.get(NotificationRow, notification_id)
        if row is None:
            raise NotFoundError("Notification introuvable")
        return Notification.model_validate(row)
