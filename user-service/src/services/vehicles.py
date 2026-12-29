"""Logique métier des véhicules."""
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from src.db import Session
from src.errors import ConflictError, NotFoundError
from src.models import UserRow, VehicleRow
from src.schemas import Vehicle, VehicleIn
from src.services import outbox
from src.services.users import get_user


def add_vehicle(user_id: int, data: VehicleIn) -> Vehicle:
    try:
        with Session.begin() as db:
            # Verrou léger : l'utilisateur ne peut pas être supprimé pendant l'ajout
            user = db.get(UserRow, user_id, with_for_update={"read": True, "key_share": True})
            if user is None:
                raise NotFoundError("Utilisateur introuvable")
            row = VehicleRow(user_id=user_id, **data.model_dump())
            db.add(row)
            db.flush()
            return Vehicle.model_validate(row)
    except IntegrityError as exc:
        raise ConflictError("Plaque déjà enregistrée") from exc


def list_vehicles(user_id: int) -> list[Vehicle]:
    get_user(user_id)
    with Session() as db:
        query = select(VehicleRow).where(VehicleRow.user_id == user_id).order_by(VehicleRow.id)
        return [Vehicle.model_validate(row) for row in db.scalars(query)]


def get_vehicle(vehicle_id: int) -> Vehicle:
    with Session() as db:
        row = db.get(VehicleRow, vehicle_id)
        if row is None:
            raise NotFoundError("Véhicule introuvable")
        return Vehicle.model_validate(row)


def delete_vehicle(vehicle_id: int) -> None:
    """L'événement prévient le service Parkings, qui annule la réservation du véhicule."""
    with Session.begin() as db:
        if db.execute(delete(VehicleRow).where(VehicleRow.id == vehicle_id)).rowcount == 0:
            raise NotFoundError("Véhicule introuvable")
        outbox.add_event(db, "vehicle.deleted", {"vehicle_id": vehicle_id})
