from fastapi import APIRouter

from src.routes.common import Limit, Offset, errors, paginate
from src.schemas import Availability, Parking, ParkingIn, ParkingUpdate
from src.services import parkings as service

router = APIRouter(prefix="/parkings", tags=["parkings"])

NOT_FOUND = errors({404: "Parking introuvable"})


@router.post("", status_code=201, summary="Créer un parking et générer ses places")
def create_parking(data: ParkingIn) -> Parking:
    return service.create_parking(data)


@router.get("", summary="Lister les parkings")
def list_parkings(limit: Limit = None, offset: Offset = 0) -> list[Parking]:
    return paginate(service.list_parkings(), limit, offset)


@router.get("/{parking_id}", summary="Détail d'un parking", responses=NOT_FOUND)
def get_parking(parking_id: int) -> Parking:
    return service.get_parking(parking_id)


@router.patch("/{parking_id}", summary="Modifier le nom ou l'adresse", responses=NOT_FOUND)
def update_parking(parking_id: int, data: ParkingUpdate) -> Parking:
    return service.update_parking(parking_id, data)


@router.delete(
    "/{parking_id}",
    status_code=204,
    summary="Supprimer un parking, ses places et ses réservations",
    responses=NOT_FOUND,
)
def delete_parking(parking_id: int) -> None:
    service.delete_parking(parking_id)


@router.get(
    "/{parking_id}/availability",
    summary="Places libres et totales par type de véhicule",
    responses=NOT_FOUND,
)
def get_availability(parking_id: int) -> Availability:
    return service.get_availability(parking_id)
