"""Logique métier des réservations."""
from typing import Optional

from src import store
from src.clients import event_bus, user_client
from src.errors import ConflictError, NotFoundError, UpstreamError
from src.schemas import Reservation, ReservationIn, SpotStatus, VehicleType
from src.services.parkings import get_parking


def _event_data(reservation: Reservation) -> dict:
    parking = store.parkings.get(reservation.parking_id)
    return {
        "reservation_id": reservation.id,
        "parking_id": reservation.parking_id,
        "parking_name": parking.name if parking else None,
        "spot_id": reservation.spot_id,
        "spot_number": reservation.spot_number,
        "user_id": reservation.user_id,
        "vehicle_id": reservation.vehicle_id,
        "plate": reservation.plate,
        "vehicle_type": reservation.vehicle_type.value,
    }


def create_reservation(parking_id: int, data: ReservationIn) -> Reservation:
    """Réserve une place libre du bon type pour le véhicule d'un utilisateur."""
    get_parking(parking_id)

    # 1. Appel gRPC au service Utilisateurs (fait avant de prendre le verrou,
    #    pour ne pas bloquer les autres réservations pendant l'appel réseau).
    vehicles = user_client.fetch_user_vehicles(data.user_id)
    vehicle = next((v for v in vehicles if v["id"] == data.vehicle_id), None)
    if vehicle is None:
        raise NotFoundError("Véhicule introuvable pour cet utilisateur")
    if vehicle["vehicle_type"] is None:
        raise UpstreamError("Type de véhicule inconnu")
    vehicle_type = VehicleType(vehicle["vehicle_type"])

    # 2. Choix et réservation de la place : section critique protégée par le verrou.
    with store.lock:
        get_parking(parking_id)  # il a pu être supprimé pendant l'appel réseau
        if any(r.vehicle_id == data.vehicle_id for r in store.reservations.values()):
            raise ConflictError("Ce véhicule a déjà une réservation")
        spot = next(
            (
                s
                for s in store.spots.values()
                if s.parking_id == parking_id
                and s.vehicle_type == vehicle_type
                and s.status == SpotStatus.free
            ),
            None,
        )
        if spot is None:
            raise ConflictError(f"Aucune place {vehicle_type.value} libre dans ce parking")
        spot.status = SpotStatus.reserved
        reservation = Reservation(
            id=next(store.reservation_ids),
            parking_id=parking_id,
            spot_id=spot.id,
            spot_number=spot.number,
            user_id=data.user_id,
            vehicle_id=data.vehicle_id,
            plate=vehicle["plate"],
            vehicle_type=vehicle_type,
        )
        store.reservations[reservation.id] = reservation
        event = _event_data(reservation)

    # 3. Événement publié après la section critique (l'appel réseau ne bloque pas le verrou).
    event_bus.publish_event(event_bus.EVENT_RESERVATION_CREATED, event)
    return reservation


def get_reservation(reservation_id: int) -> Reservation:
    reservation = store.reservations.get(reservation_id)
    if reservation is None:
        raise NotFoundError("Réservation introuvable")
    return reservation


def list_reservations(user_id: Optional[int] = None) -> list[Reservation]:
    with store.lock:
        return [
            r
            for r in store.reservations.values()
            if user_id is None or r.user_id == user_id
        ]


def list_parking_reservations(parking_id: int) -> list[Reservation]:
    with store.lock:
        get_parking(parking_id)
        return [r for r in store.reservations.values() if r.parking_id == parking_id]


def cancel_reservation(reservation_id: int) -> None:
    """Annule une réservation et libère la place."""
    with store.lock:
        reservation = get_reservation(reservation_id)
        del store.reservations[reservation_id]
        if reservation.spot_id in store.spots:
            store.spots[reservation.spot_id].status = SpotStatus.free
        event = _event_data(reservation)
    event_bus.publish_event(event_bus.EVENT_RESERVATION_CANCELLED, event)
