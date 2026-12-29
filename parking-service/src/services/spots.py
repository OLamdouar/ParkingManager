"""Logique métier des places."""
from typing import Optional

from sqlalchemy import select

from src.clients import cache
from src.db import Session, paginate
from src.errors import ConflictError, NotFoundError
from src.models import ReservationRow, SpotRow
from src.schemas import Spot, SpotStatus, VehicleType
from src.services.parkings import find_parking


def list_spots(
    parking_id: int,
    vehicle_type: Optional[VehicleType] = None,
    status: Optional[SpotStatus] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> list[Spot]:
    query = select(SpotRow).where(SpotRow.parking_id == parking_id).order_by(SpotRow.number)
    if vehicle_type is not None:
        query = query.where(SpotRow.vehicle_type == vehicle_type)
    if status is not None:
        query = query.where(SpotRow.status == status)
    with Session() as db:
        find_parking(db, parking_id)
        return [Spot.model_validate(row) for row in db.scalars(paginate(query, limit, offset))]


def get_spot(spot_id: int) -> Spot:
    with Session() as db:
        row = db.get(SpotRow, spot_id)
        if row is None:
            raise NotFoundError("Place introuvable")
        return Spot.model_validate(row)


def update_status(spot_id: int, status: SpotStatus) -> Spot:
    with Session.begin() as db:
        # Verrou sur la place : aucune réservation ne peut la prendre entre la
        # vérification et la modification.
        row = db.get(SpotRow, spot_id, with_for_update=True)
        if row is None:
            raise NotFoundError("Place introuvable")
        # Libérer une place encore réservée permettrait de l'attribuer deux fois.
        if status == SpotStatus.free and db.scalar(
            select(ReservationRow.id).where(ReservationRow.spot_id == spot_id)
        ):
            raise ConflictError("Place réservée : annulez d'abord la réservation")
        row.status = status
        db.flush()
        spot = Spot.model_validate(row)
    cache.changed(spot.parking_id)
    return spot
