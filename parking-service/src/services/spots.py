"""Logique métier des places."""
from typing import Optional

from src import store
from src.errors import NotFoundError
from src.schemas import Spot, SpotStatus, VehicleType
from src.services.parkings import get_parking


def list_spots(
    parking_id: int,
    vehicle_type: Optional[VehicleType] = None,
    status: Optional[SpotStatus] = None,
) -> list[Spot]:
    with store.lock:
        get_parking(parking_id)
        return [
            s
            for s in store.spots.values()
            if s.parking_id == parking_id
            and (vehicle_type is None or s.vehicle_type == vehicle_type)
            and (status is None or s.status == status)
        ]


def get_spot(spot_id: int) -> Spot:
    spot = store.spots.get(spot_id)
    if spot is None:
        raise NotFoundError("Place introuvable")
    return spot


def update_status(spot_id: int, status: SpotStatus) -> Spot:
    with store.lock:
        spot = get_spot(spot_id)
        spot.status = status
        return spot
