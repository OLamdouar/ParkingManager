from fastapi import APIRouter

from src.auth import Caller, SignedIn, own_or_chosen
from src.errors import NotFoundError
from src.routes.common import errors
from src.schemas import Vehicle, VehicleIn
from src.services import vehicles as service

router = APIRouter(tags=["vehicles"])

USER_NOT_FOUND = {404: "Utilisateur introuvable"}
VEHICLE_NOT_FOUND = {404: "Véhicule introuvable"}


def _own_vehicle(vehicle_id: int, caller: Caller) -> Vehicle:
    """404 aussi pour le véhicule d'un autre : ne pas révéler qu'il existe."""
    vehicle = service.get_vehicle(vehicle_id)
    if not caller.can_see(vehicle.user_id):
        raise NotFoundError("Véhicule introuvable")
    return vehicle


@router.post(
    "/users/{user_id}/vehicles",
    status_code=201,
    summary="Ajouter un véhicule à un utilisateur",
    responses=errors({**USER_NOT_FOUND, 409: "Plaque déjà enregistrée"}),
)
def add_vehicle(user_id: int, data: VehicleIn, caller: SignedIn) -> Vehicle:
    return service.add_vehicle(own_or_chosen(caller, user_id), data)


@router.get(
    "/users/{user_id}/vehicles",
    summary="Lister les véhicules d'un utilisateur",
    responses=errors(USER_NOT_FOUND),
)
def list_vehicles(user_id: int, caller: SignedIn) -> list[Vehicle]:
    return service.list_vehicles(own_or_chosen(caller, user_id))


@router.get(
    "/vehicles/{vehicle_id}",
    summary="Détail d'un véhicule",
    responses=errors(VEHICLE_NOT_FOUND),
)
def get_vehicle(vehicle_id: int, caller: SignedIn) -> Vehicle:
    return _own_vehicle(vehicle_id, caller)


@router.delete(
    "/vehicles/{vehicle_id}",
    status_code=204,
    summary="Supprimer un véhicule",
    responses=errors(VEHICLE_NOT_FOUND),
)
def delete_vehicle(vehicle_id: int, caller: SignedIn) -> None:
    service.delete_vehicle(_own_vehicle(vehicle_id, caller).id)
