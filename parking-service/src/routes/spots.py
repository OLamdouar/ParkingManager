from typing import Optional

from fastapi import APIRouter

from src.auth import Admin
from src.clients.cache import cached
from src.routes.common import Limit, Offset, errors
from src.schemas import Spot, SpotStatus, SpotStatusUpdate, VehicleType
from src.services import spots as service

router = APIRouter(tags=["spots"])

SPOT_NOT_FOUND = {404: "Place introuvable"}


@router.get(
    "/parkings/{parking_id}/spots",
    summary="Lister les places d'un parking",
    response_model=list[Spot],
    responses=errors({404: "Parking introuvable"}),
)
def list_spots(
    parking_id: int,
    vehicle_type: Optional[VehicleType] = None,
    status: Optional[SpotStatus] = None,
    limit: Limit = None,
    offset: Offset = 0,
):
    return cached(
        parking_id,
        f"spots:{vehicle_type}:{status}:{limit}:{offset}",
        lambda: service.list_spots(parking_id, vehicle_type, status, limit, offset),
    )


@router.get("/spots/{spot_id}", summary="Détail d'une place", responses=errors(SPOT_NOT_FOUND))
def get_spot(spot_id: int) -> Spot:
    return service.get_spot(spot_id)


@router.patch(
    "/spots/{spot_id}",
    summary="Changer le statut d'une place (administrateur)",
    responses=errors({**SPOT_NOT_FOUND, 409: "La place a une réservation en cours"}),
)
def update_spot_status(spot_id: int, data: SpotStatusUpdate, caller: Admin) -> Spot:
    """Une place réservée ne peut pas repasser à `free` : il faut annuler la réservation."""
    return service.update_status(spot_id, data.status)
