"""Logique métier des parkings."""
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from src.db import Session, paginate
from src.errors import NotFoundError
from src.models import ParkingRow, SpotRow
from src.schemas import (
    Availability,
    Parking,
    ParkingIn,
    ParkingUpdate,
    SpotCount,
    SpotStatus,
    VehicleType,
)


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
        return Parking.model_validate(row)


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
        return Parking.model_validate(row)


def delete_parking(parking_id: int) -> None:
    """Supprime le parking ; la base supprime aussi ses places et réservations (CASCADE)."""
    with Session.begin() as db:
        result = db.execute(delete(ParkingRow).where(ParkingRow.id == parking_id))
        if result.rowcount == 0:
            raise NotFoundError("Parking introuvable")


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
