"""Logique métier des véhicules."""
from src import store
from src.errors import ConflictError, NotFoundError
from src.schemas import Vehicle, VehicleIn
from src.services.users import get_user


def add_vehicle(user_id: int, data: VehicleIn) -> Vehicle:
    with store.lock:
        get_user(user_id)
        if any(v.plate == data.plate for v in store.vehicles.values()):
            raise ConflictError("Plaque déjà enregistrée")
        vehicle = Vehicle(
            id=next(store.vehicle_ids), user_id=user_id, **data.model_dump()
        )
        store.vehicles[vehicle.id] = vehicle
        return vehicle


def list_vehicles(user_id: int) -> list[Vehicle]:
    with store.lock:
        get_user(user_id)
        return [v for v in store.vehicles.values() if v.user_id == user_id]


def get_vehicle(vehicle_id: int) -> Vehicle:
    vehicle = store.vehicles.get(vehicle_id)
    if vehicle is None:
        raise NotFoundError("Véhicule introuvable")
    return vehicle


def delete_vehicle(vehicle_id: int) -> None:
    with store.lock:
        get_vehicle(vehicle_id)
        del store.vehicles[vehicle_id]
