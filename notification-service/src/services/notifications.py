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


def handle_event(raw: str) -> Optional[Notification]:
    """Enregistre un événement comme notification. Ignore les messages invalides et les doublons.

    Si la base ne répond pas, l'erreur remonte au listener, qui réessaiera.
    """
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
        with Session.begin() as db:
            row = db.scalar(
                insert(NotificationRow)
                .values(event_id=event_id, **content.model_dump())
                .on_conflict_do_nothing(index_elements=["event_id"])
                .returning(NotificationRow)
            )
            notification = Notification.model_validate(row) if row else None
    # JSON invalide, champ du mauvais type, ou valeur refusée par PostgreSQL : réessayer ne sert à rien
    except (ValueError, TypeError, AttributeError, DataError) as exc:
        logger.warning("Message ignoré : %s", exc)
        return None
    if notification is None:
        logger.info("Événement %s déjà enregistré", event_id)
        return None
    logger.info("NOTIFICATION [%s] → %s", event, notification.message)
    return notification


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
