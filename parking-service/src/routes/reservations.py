from typing import Optional

from fastapi import APIRouter, Query

from src.schemas import Reservation, ReservationIn
from src.services import reservations as service

router = APIRouter()


@router.post(
    "/parkings/{parking_id}/reservations", response_model=Reservation, status_code=201
)
def create_reservation(parking_id: int, data: ReservationIn) -> Reservation:
    return service.create_reservation(parking_id, data)


@router.get("/reservations", response_model=list[Reservation])
def list_reservations(user_id: Optional[int] = Query(default=None)) -> list[Reservation]:
    return service.list_reservations(user_id)


@router.delete("/reservations/{reservation_id}", status_code=204)
def cancel_reservation(reservation_id: int) -> None:
    service.cancel_reservation(reservation_id)
