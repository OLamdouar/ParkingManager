from fastapi import APIRouter

from src.schemas import Vehicle, VehicleIn
from src.services import vehicles as service

router = APIRouter()


@router.post("/users/{user_id}/vehicles", response_model=Vehicle, status_code=201)
def add_vehicle(user_id: int, data: VehicleIn) -> Vehicle:
    return service.add_vehicle(user_id, data)


@router.get("/users/{user_id}/vehicles", response_model=list[Vehicle])
def list_vehicles(user_id: int) -> list[Vehicle]:
    return service.list_vehicles(user_id)


@router.delete("/vehicles/{vehicle_id}", status_code=204)
def delete_vehicle(vehicle_id: int) -> None:
    service.delete_vehicle(vehicle_id)
