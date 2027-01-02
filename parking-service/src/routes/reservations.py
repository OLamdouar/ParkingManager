from typing import Annotated, Optional

from fastapi import APIRouter, Header, Path

from src import config, rate_limit
from src.auth import Admin, Caller, SignedIn, own_or_chosen
from src.errors import NotFoundError
from src.routes.common import Limit, Offset, errors
from src.schemas import Reservation, ReservationIn, ReservationRequest
from src.services import reservations as service

router = APIRouter(tags=["reservations"])

RESERVATION_NOT_FOUND = errors({404: "Réservation introuvable"})


def _own_reservation(reservation_id: int, caller: Caller) -> Reservation:
    """404 aussi pour la réservation d'un autre : ne pas révéler qu'elle existe."""
    reservation = service.get_reservation(reservation_id)
    if not caller.can_see(reservation.user_id):
        raise NotFoundError("Réservation introuvable")
    return reservation


@router.post(
    "/parkings/{parking_id}/reservations",
    status_code=201,
    summary="Réserver une place",
    responses=errors(
        {
            404: "Parking, utilisateur ou véhicule introuvable",
            409: "Aucune place libre, véhicule déjà garé, ou trop de réservations en cours",
            429: "Trop de demandes",
            502: "Réponse inattendue du service Utilisateurs",
            503: "Service Utilisateurs indisponible",
        }
    ),
)
def create_reservation(
    parking_id: int,
    data: ReservationRequest,
    caller: SignedIn,
    idempotency_key: Annotated[Optional[str], Header(min_length=8, max_length=100)] = None,
) -> Reservation:
    """Attribue à la personne connectée une place libre du même type que son véhicule.

    Avec l'en-tête `Idempotency-Key`, la même demande peut être envoyée plusieurs fois : elle
    ne crée qu'une réservation et renvoie toujours le premier résultat.
    """
    rate_limit.check("reservation", caller.id, config.RESERVATION_LIMIT)
    booking = ReservationIn(user_id=caller.id, vehicle_id=data.vehicle_id)
    return service.create_reservation(parking_id, booking, idempotency_key)


@router.get(
    "/parkings/{parking_id}/reservations",
    summary="Lister les réservations d'un parking (administrateur)",
    responses=errors({404: "Parking introuvable"}),
)
def list_parking_reservations(
    parking_id: int, caller: Admin, limit: Limit = None, offset: Offset = 0
) -> list[Reservation]:
    return service.list_parking_reservations(parking_id, limit, offset)


@router.get("/reservations", summary="Mes réservations")
def list_reservations(
    caller: SignedIn, user_id: Optional[int] = None, limit: Limit = None, offset: Offset = 0
) -> list[Reservation]:
    """`user_id` : un autre utilisateur, pour un administrateur."""
    return service.list_reservations(own_or_chosen(caller, user_id), limit, offset)


@router.get(
    "/reservations/{reservation_id}",
    summary="Détail d'une réservation",
    responses=RESERVATION_NOT_FOUND,
)
def get_reservation(reservation_id: int, caller: SignedIn) -> Reservation:
    return _own_reservation(reservation_id, caller)


@router.get(
    "/reservations/code/{code}",
    summary="Vérifier un billet, comme à l'entrée du parking (administrateur)",
    responses=errors({404: "Billet non valable"}),
)
def check_ticket(code: Annotated[str, Path(max_length=20)], caller: Admin) -> Reservation:
    return service.find_ticket(code)


@router.delete(
    "/reservations/{reservation_id}",
    status_code=204,
    summary="Annuler une réservation et libérer la place",
    responses=RESERVATION_NOT_FOUND,
)
def cancel_reservation(reservation_id: int, caller: SignedIn) -> None:
    service.cancel_reservation(_own_reservation(reservation_id, caller).id)
