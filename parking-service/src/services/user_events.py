"""Réagit aux suppressions annoncées par le service Utilisateurs."""
import json
import logging

from sqlalchemy import select

from src.db import Session
from src.errors import NotFoundError
from src.models import ReservationRow
from src.services.reservations import cancel_reservation

logger = logging.getLogger("parking")

# Événement -> champ qui désigne les réservations à annuler, et raison donnée à l'utilisateur
DELETIONS = {
    "user.deleted": ("user_id", "user_deleted"),
    "vehicle.deleted": ("vehicle_id", "vehicle_deleted"),
}


def handle_event(raw: str) -> None:
    """Annule les réservations de l'utilisateur ou du véhicule supprimé.

    Peut être répété sans risque : une réservation déjà annulée est ignorée.
    """
    try:
        data = json.loads(raw)
        field, reason = DELETIONS[data["event"]]
        deleted_id = data[field]
        if type(deleted_id) is not int:
            raise ValueError(f"{field} invalide")
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("Événement ignoré : %r", exc)
        return
    with Session() as db:
        column = getattr(ReservationRow, field)
        ids = db.scalars(select(ReservationRow.id).where(column == deleted_id)).all()
    for reservation_id in ids:
        try:
            cancel_reservation(reservation_id, reason=reason)
        except NotFoundError:  # annulée entre-temps
            continue
        logger.info("Réservation %s annulée (%s)", reservation_id, reason)
