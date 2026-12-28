from typing import Optional

from fastapi import APIRouter

from src.routes.common import Limit, Offset, errors, paginate
from src.schemas import Reservation, ReservationIn
from src.services import reservations as service

router = APIRouter(tags=["reservations"])

RESERVATION_NOT_FOUND = errors({404: "Réservation introuvable"})


@router.post(
    "/parkings/{parking_id}/reservations",
    status_code=201,
    summary="Réserver une place",
    responses=errors(
        {
            404: "Parking, utilisateur ou véhicule introuvable",
            409: "Aucune place libre, ou véhicule ayant déjà une réservation",
            502: "Réponse inattendue du service Utilisateurs",
            503: "Service Utilisateurs indisponible",
        }
    ),
)
def create_reservation(parking_id: int, data: ReservationIn) -> Reservation:
    """Attribue une place libre du même type que le véhicule de l'utilisateur."""
    return service.create_reservation(parking_id, data)


@router.get(
    "/parkings/{parking_id}/reservations",
    summary="Lister les réservations d'un parking",
    responses=errors({404: "Parking introuvable"}),
)
def list_parking_reservations(
    parking_id: int, limit: Limit = None, offset: Offset = 0
) -> list[Reservation]:
    return paginate(service.list_parking_reservations(parking_id), limit, offset)


@router.get("/reservations", summary="Lister les réservations")
def list_reservations(
    user_id: Optional[int] = None, limit: Limit = None, offset: Offset = 0
) -> list[Reservation]:
    return paginate(service.list_reservations(user_id), limit, offset)


@router.get(
    "/reservations/{reservation_id}",
    summary="Détail d'une réservation",
    responses=RESERVATION_NOT_FOUND,
)
def get_reservation(reservation_id: int) -> Reservation:
    return service.get_reservation(reservation_id)


@router.delete(
    "/reservations/{reservation_id}",
    status_code=204,
    summary="Annuler une réservation et libérer la place",
    responses=RESERVATION_NOT_FOUND,
)
def cancel_reservation(reservation_id: int) -> None:
    service.cancel_reservation(reservation_id)
