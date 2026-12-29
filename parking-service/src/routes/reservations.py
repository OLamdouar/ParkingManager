from typing import Annotated, Optional

from fastapi import APIRouter, Header

from src.routes.common import Limit, Offset, errors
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
def create_reservation(
    parking_id: int,
    data: ReservationIn,
    idempotency_key: Annotated[Optional[str], Header(min_length=8, max_length=100)] = None,
) -> Reservation:
    """Attribue une place libre du même type que le véhicule de l'utilisateur.

    Avec l'en-tête `Idempotency-Key`, la même demande peut être envoyée plusieurs fois : elle
    ne crée qu'une réservation et renvoie toujours le premier résultat.
    """
    return service.create_reservation(parking_id, data, idempotency_key)


@router.get(
    "/parkings/{parking_id}/reservations",
    summary="Lister les réservations d'un parking",
    responses=errors({404: "Parking introuvable"}),
)
def list_parking_reservations(
    parking_id: int, limit: Limit = None, offset: Offset = 0
) -> list[Reservation]:
    return service.list_parking_reservations(parking_id, limit, offset)


@router.get("/reservations", summary="Lister les réservations")
def list_reservations(
    user_id: Optional[int] = None, limit: Limit = None, offset: Offset = 0
) -> list[Reservation]:
    return service.list_reservations(user_id, limit, offset)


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
