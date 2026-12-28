from typing import Optional

from fastapi import APIRouter, Query

from src.schemas import Spot, SpotStatus, SpotStatusUpdate, VehicleType
from src.services import spots as service

router = APIRouter()


@router.get("/parkings/{parking_id}/spots", response_model=list[Spot])
def list_spots(
    parking_id: int,
    vehicle_type: Optional[VehicleType] = Query(default=None),
    status: Optional[SpotStatus] = Query(default=None),
) -> list[Spot]:
    return service.list_spots(parking_id, vehicle_type, status)


@router.patch("/spots/{spot_id}", response_model=Spot)
def update_spot_status(spot_id: int, data: SpotStatusUpdate) -> Spot:
    return service.update_status(spot_id, data.status)
