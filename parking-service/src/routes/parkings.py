from fastapi import APIRouter

from src.schemas import Parking, ParkingIn
from src.services import parkings as service

router = APIRouter()


@router.post("/parkings", response_model=Parking, status_code=201)
def create_parking(data: ParkingIn) -> Parking:
    return service.create_parking(data)


@router.get("/parkings", response_model=list[Parking])
def list_parkings() -> list[Parking]:
    return service.list_parkings()


@router.get("/parkings/{parking_id}", response_model=Parking)
def get_parking(parking_id: int) -> Parking:
    return service.get_parking(parking_id)


@router.delete("/parkings/{parking_id}", status_code=204)
def delete_parking(parking_id: int) -> None:
    service.delete_parking(parking_id)


@router.get("/parkings/{parking_id}/availability")
def availability(parking_id: int) -> dict:
    return service.get_availability(parking_id)
