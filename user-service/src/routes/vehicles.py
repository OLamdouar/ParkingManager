from fastapi import APIRouter

from src.routes.common import errors
from src.schemas import Vehicle, VehicleIn
from src.services import vehicles as service

router = APIRouter(tags=["vehicles"])

USER_NOT_FOUND = {404: "Utilisateur introuvable"}
VEHICLE_NOT_FOUND = {404: "Véhicule introuvable"}


@router.post(
    "/users/{user_id}/vehicles",
    status_code=201,
    summary="Ajouter un véhicule à un utilisateur",
    responses=errors({**USER_NOT_FOUND, 409: "Plaque déjà enregistrée"}),
)
def add_vehicle(user_id: int, data: VehicleIn) -> Vehicle:
    return service.add_vehicle(user_id, data)


# Pas de pagination : le service Parkings a besoin de la liste complète.
@router.get(
    "/users/{user_id}/vehicles",
    summary="Lister les véhicules d'un utilisateur",
    responses=errors(USER_NOT_FOUND),
)
def list_vehicles(user_id: int) -> list[Vehicle]:
    return service.list_vehicles(user_id)


@router.get(
    "/vehicles/{vehicle_id}",
    summary="Détail d'un véhicule",
    responses=errors(VEHICLE_NOT_FOUND),
)
def get_vehicle(vehicle_id: int) -> Vehicle:
    return service.get_vehicle(vehicle_id)


@router.delete(
    "/vehicles/{vehicle_id}",
    status_code=204,
    summary="Supprimer un véhicule",
    responses=errors(VEHICLE_NOT_FOUND),
)
def delete_vehicle(vehicle_id: int) -> None:
    service.delete_vehicle(vehicle_id)
