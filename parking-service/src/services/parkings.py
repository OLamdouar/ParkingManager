"""Logique métier des parkings."""
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from src.clients import cache
from src.db import Session, paginate
from src.errors import NotFoundError
from src.models import ParkingRow, ReservationRow, SpotRow
from src.schemas import (
    Availability,
    Parking,
    ParkingIn,
    ParkingUpdate,
    Reservation,
    SpotCount,
    SpotStatus,
    VehicleType,
)
from src.services import outbox

RESERVATION_CREATED = "reservation.created"
RESERVATION_CANCELLED = "reservation.cancelled"


def reservation_event(reservation: Reservation, parking_name: str, **extra) -> dict:
    """Contenu complet : le destinataire n'a pas besoin de rappeler ce service."""
    # Le code du billet reste ici : les autres services n'en ont pas besoin
    data = reservation.model_dump(mode="json", exclude={"code"})
    return {"reservation_id": data.pop("id"), "parking_name": parking_name, **data, **extra}


def find_parking(db: DbSession, parking_id: int, lock: bool = False) -> ParkingRow:
    """Avec `lock`, le parking ne peut pas être supprimé avant la fin de la transaction."""
    row = db.get(
        ParkingRow,
        parking_id,
        with_for_update={"read": True, "key_share": True} if lock else None,
    )
    if row is None:
        raise NotFoundError("Parking introuvable")
    return row


def create_parking(data: ParkingIn) -> Parking:
    """Crée un parking et génère ses places : d'abord les voitures, puis les motos."""
    types = [VehicleType.car] * data.car_spots + [
        VehicleType.motorcycle
    ] * data.motorcycle_spots
    with Session.begin() as db:
        row = ParkingRow(**data.model_dump())
        db.add(row)
        db.flush()
        db.add_all(
            SpotRow(parking_id=row.id, number=number, vehicle_type=vehicle_type)
            for number, vehicle_type in enumerate(types, start=1)
        )
        parking = Parking.model_validate(row)
    cache.changed(cache.ALL_PARKINGS)
    return parking


def list_parkings(limit: Optional[int] = None, offset: int = 0) -> list[Parking]:
    with Session() as db:
        query = paginate(select(ParkingRow).order_by(ParkingRow.id), limit, offset)
        return [Parking.model_validate(row) for row in db.scalars(query)]


def get_parking(parking_id: int) -> Parking:
    with Session() as db:
        return Parking.model_validate(find_parking(db, parking_id))


def update_parking(parking_id: int, data: ParkingUpdate) -> Parking:
    with Session.begin() as db:
        row = find_parking(db, parking_id)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(row, field, value)
        db.flush()
        parking = Parking.model_validate(row)
    cache.changed(cache.ALL_PARKINGS, parking_id)
    return parking


def delete_parking(parking_id: int) -> None:
    """Supprime le parking ; la base supprime aussi ses places et réservations (CASCADE).

    Les personnes qui avaient une réservation sont prévenues par un événement.
    """
    with Session.begin() as db:
        # Verrou exclusif : aucune réservation ne peut s'ajouter pendant la suppression
        parking = db.get(ParkingRow, parking_id, with_for_update=True)
        if parking is None:
            raise NotFoundError("Parking introuvable")
        rows = db.scalars(
            select(ReservationRow)
            .where(ReservationRow.parking_id == parking_id)
            .order_by(ReservationRow.id)
        )
        for row in rows:
            data = reservation_event(
                Reservation.model_validate(row), parking.name, reason="parking_deleted"
            )
            outbox.add_event(db, RESERVATION_CANCELLED, data)
        db.flush()
        db.execute(delete(ParkingRow).where(ParkingRow.id == parking_id))
    cache.changed(cache.ALL_PARKINGS, parking_id)


def get_availability(parking_id: int) -> Availability:
    summary = {t: SpotCount() for t in VehicleType}
    with Session() as db:
        find_parking(db, parking_id)
        rows = db.execute(
            select(
                SpotRow.vehicle_type,
                func.count(),
                func.count().filter(SpotRow.status == SpotStatus.free),
            )
            .where(SpotRow.parking_id == parking_id)
            .group_by(SpotRow.vehicle_type)
        )
        for vehicle_type, total, free in rows:
            summary[vehicle_type] = SpotCount(total=total, free=free)
    return Availability(parking_id=parking_id, availability=summary)
