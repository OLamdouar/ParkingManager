from fastapi import APIRouter

from src.auth import Admin
from src.clients.cache import ALL_PARKINGS, cached
from src.routes.common import Limit, Offset, errors
from src.schemas import Availability, Parking, ParkingIn, ParkingUpdate
from src.services import parkings as service

router = APIRouter(prefix="/parkings", tags=["parkings"])

NOT_FOUND = errors({404: "Parking introuvable"})


@router.post("", status_code=201, summary="Créer un parking et générer ses places (administrateur)")
def create_parking(data: ParkingIn, caller: Admin) -> Parking:
    return service.create_parking(data)


@router.get("", summary="Lister les parkings", response_model=list[Parking])
def list_parkings(limit: Limit = None, offset: Offset = 0):
    return cached(ALL_PARKINGS, f"{limit}:{offset}", lambda: service.list_parkings(limit, offset))


@router.get(
    "/{parking_id}", summary="Détail d'un parking", response_model=Parking, responses=NOT_FOUND
)
def get_parking(parking_id: int):
    return cached(parking_id, "detail", lambda: service.get_parking(parking_id))


@router.patch("/{parking_id}", summary="Modifier le nom ou l'adresse (administrateur)", responses=NOT_FOUND)
def update_parking(parking_id: int, data: ParkingUpdate, caller: Admin) -> Parking:
    return service.update_parking(parking_id, data)


@router.delete(
    "/{parking_id}",
    status_code=204,
    summary="Supprimer un parking, ses places et ses réservations (administrateur)",
    responses=NOT_FOUND,
)
def delete_parking(parking_id: int, caller: Admin) -> None:
    service.delete_parking(parking_id)


@router.get(
    "/{parking_id}/availability",
    summary="Places libres et totales par type de véhicule",
    response_model=Availability,
    responses=NOT_FOUND,
)
def get_availability(parking_id: int):
    return cached(parking_id, "availability", lambda: service.get_availability(parking_id))
