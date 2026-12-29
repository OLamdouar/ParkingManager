"""Logique métier des réservations."""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.clients import event_bus, user_client
from src.db import Session, paginate
from src.errors import ConflictError, NotFoundError, UpstreamError
from src.models import ReservationRow, SpotRow
from src.schemas import Reservation, ReservationIn, SpotStatus, VehicleType
from src.services.parkings import find_parking, get_parking

VEHICLE_ALREADY_RESERVED = "Ce véhicule a déjà une réservation"


def _event_data(reservation: Reservation, parking_name: str) -> dict:
    return {
        "reservation_id": reservation.id,
        "parking_id": reservation.parking_id,
        "parking_name": parking_name,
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

    # 1. Appel gRPC au service Utilisateurs (fait avant la transaction, pour ne pas
    #    garder de verrou pendant l'appel réseau).
    vehicles = user_client.fetch_user_vehicles(data.user_id)
    vehicle = next((v for v in vehicles if v["id"] == data.vehicle_id), None)
    if vehicle is None:
        raise NotFoundError("Véhicule introuvable pour cet utilisateur")
    if vehicle["vehicle_type"] is None:
        raise UpstreamError("Type de véhicule inconnu")
    vehicle_type = VehicleType(vehicle["vehicle_type"])

    # 2. Choix et réservation de la place, dans une seule transaction.
    try:
        with Session.begin() as db:
            parking = find_parking(db, parking_id, lock=True)
            if db.scalar(
                select(ReservationRow.id).where(ReservationRow.vehicle_id == data.vehicle_id)
            ):
                raise ConflictError(VEHICLE_ALREADY_RESERVED)
            # FOR UPDATE SKIP LOCKED : deux réservations simultanées, même depuis deux
            # instances du service, prennent forcément deux places différentes.
            spot = db.scalar(
                select(SpotRow)
                .where(
                    SpotRow.parking_id == parking_id,
                    SpotRow.vehicle_type == vehicle_type,
                    SpotRow.status == SpotStatus.free,
                )
                .order_by(SpotRow.number)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if spot is None:
                raise ConflictError(f"Aucune place {vehicle_type.value} libre dans ce parking")
            spot.status = SpotStatus.reserved
            row = ReservationRow(
                parking_id=parking_id,
                spot_id=spot.id,
                spot_number=spot.number,
                user_id=data.user_id,
                vehicle_id=data.vehicle_id,
                plate=vehicle["plate"],
                vehicle_type=vehicle_type,
            )
            db.add(row)
            db.flush()
            reservation = Reservation.model_validate(row)
            event = _event_data(reservation, parking.name)
    except IntegrityError as exc:
        # Le même véhicule a été réservé par une requête simultanée
        raise ConflictError(VEHICLE_ALREADY_RESERVED) from exc

    # 3. Événement publié une fois la transaction validée.
    event_bus.publish_event(event_bus.EVENT_RESERVATION_CREATED, event)
    return reservation


def get_reservation(reservation_id: int) -> Reservation:
    with Session() as db:
        row = db.get(ReservationRow, reservation_id)
        if row is None:
            raise NotFoundError("Réservation introuvable")
        return Reservation.model_validate(row)


def list_reservations(
    user_id: Optional[int] = None, limit: Optional[int] = None, offset: int = 0
) -> list[Reservation]:
    query = select(ReservationRow).order_by(ReservationRow.id)
    if user_id is not None:
        query = query.where(ReservationRow.user_id == user_id)
    with Session() as db:
        rows = db.scalars(paginate(query, limit, offset))
        return [Reservation.model_validate(row) for row in rows]


def list_parking_reservations(
    parking_id: int, limit: Optional[int] = None, offset: int = 0
) -> list[Reservation]:
    query = (
        select(ReservationRow)
        .where(ReservationRow.parking_id == parking_id)
        .order_by(ReservationRow.id)
    )
    with Session() as db:
        find_parking(db, parking_id)
        rows = db.scalars(paginate(query, limit, offset))
        return [Reservation.model_validate(row) for row in rows]


def cancel_reservation(reservation_id: int) -> None:
    """Annule une réservation et libère la place."""
    parking_id = get_reservation(reservation_id).parking_id
    with Session.begin() as db:
        # Toujours verrouiller dans l'ordre parking, place, réservation (évite les interblocages)
        parking = find_parking(db, parking_id, lock=True)
        spot = db.scalar(
            select(SpotRow)
            .join(ReservationRow, ReservationRow.spot_id == SpotRow.id)
            .where(ReservationRow.id == reservation_id)
            .with_for_update(of=SpotRow)
        )
        row = db.get(ReservationRow, reservation_id, with_for_update=True)
        if spot is None or row is None:  # annulée par une requête simultanée
            raise NotFoundError("Réservation introuvable")
        spot.status = SpotStatus.free
        event = _event_data(Reservation.model_validate(row), parking.name)
        db.delete(row)
    event_bus.publish_event(event_bus.EVENT_RESERVATION_CANCELLED, event)
