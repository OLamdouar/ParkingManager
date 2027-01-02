"""Logique métier des réservations."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from src import config
from src.clients import cache, user_client
from src.db import Session, paginate
from src.errors import ConflictError, NotFoundError, UpstreamError
from src.models import ReservationRequestRow, ReservationRow, SpotRow
from src.schemas import Reservation, ReservationIn, SpotStatus, VehicleType
from src.services import outbox
from src.services.parkings import (
    RESERVATION_CANCELLED,
    RESERVATION_CREATED,
    find_parking,
    get_parking,
    reservation_event,
)

VEHICLE_ALREADY_RESERVED = "Ce véhicule a déjà une réservation"
RESERVATION_LOCK = 2  # numéro du verrou, différent de celui de db.py


def _find_previous(key: Optional[str], parking_id: int, data: ReservationIn) -> Optional[Reservation]:
    """Résultat de la même demande, si elle a déjà abouti."""
    if key is None:
        return None
    with Session() as db:
        row = db.get(ReservationRequestRow, key)
        if row is None:
            return None
        previous = Reservation.model_validate(row.reservation)
    if (previous.parking_id, previous.user_id, previous.vehicle_id) != (
        parking_id,
        data.user_id,
        data.vehicle_id,
    ):
        raise ConflictError("Cette clé a déjà servi pour une autre réservation")
    return previous


def create_reservation(
    parking_id: int, data: ReservationIn, key: Optional[str] = None
) -> Reservation:
    """Réserve une place libre du bon type pour le véhicule d'un utilisateur.

    Avec une clé, la demande peut être répétée sans risque : si la première a abouti mais que
    sa réponse s'est perdue, la suivante renvoie la même réservation.
    """
    if previous := _find_previous(key, parking_id, data):
        return previous
    get_parking(parking_id)

    # 1. Appel gRPC au service Utilisateurs (fait avant la transaction, pour ne pas
    #    garder de verrou pendant l'appel réseau).
    vehicles = user_client.fetch_user_vehicles(data.user_id)
    vehicle = next((v for v in vehicles if v["id"] == data.vehicle_id), None)
    if vehicle is None:
        raise NotFoundError("Véhicule introuvable pour cet utilisateur")
    if vehicle["vehicle_type"] is None:
        raise UpstreamError("Type de véhicule inconnu")

    # 2. Réservation. En cas de conflit, la même demande a pu aboutir entre-temps.
    try:
        reservation = _book_spot(parking_id, data, vehicle, key)
        cache.changed(parking_id)
        return reservation
    except (ConflictError, IntegrityError) as exc:
        if previous := _find_previous(key, parking_id, data):
            return previous
        if isinstance(exc, IntegrityError):
            # Le même véhicule a été réservé par une requête simultanée
            raise ConflictError(VEHICLE_ALREADY_RESERVED) from exc
        raise


def _book_spot(
    parking_id: int, data: ReservationIn, vehicle: dict, key: Optional[str]
) -> Reservation:
    """Choisit la place et enregistre la réservation et son événement, en une transaction."""
    vehicle_type = VehicleType(vehicle["vehicle_type"])
    with Session.begin() as db:
        # Une personne à la fois : sinon, des demandes simultanées dépasseraient la limite
        db.execute(select(func.pg_advisory_xact_lock(RESERVATION_LOCK, data.user_id)))
        parking = find_parking(db, parking_id, lock=True)
        if db.scalar(
            select(ReservationRow.id).where(ReservationRow.vehicle_id == data.vehicle_id)
        ):
            raise ConflictError(VEHICLE_ALREADY_RESERVED)
        active = db.scalar(
            select(func.count()).select_from(ReservationRow).where(ReservationRow.user_id == data.user_id)
        )
        if active >= config.MAX_ACTIVE_RESERVATIONS:
            raise ConflictError(f"Vous avez déjà {active} réservations en cours, le maximum")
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
        if key is not None:
            db.add(
                ReservationRequestRow(key=key, reservation=reservation.model_dump(mode="json"))
            )
        outbox.add_event(db, RESERVATION_CREATED, reservation_event(reservation, parking.name))
        return reservation


def get_reservation(reservation_id: int) -> Reservation:
    with Session() as db:
        row = db.get(ReservationRow, reservation_id)
        if row is None:
            raise NotFoundError("Réservation introuvable")
        return Reservation.model_validate(row)


def find_ticket(code: str) -> Reservation:
    """Réservation d'un billet. Annulée, elle n'existe plus : son billet n'est plus valable."""
    with Session() as db:
        row = db.scalar(select(ReservationRow).where(ReservationRow.code == code.upper()))
        if row is None:
            raise NotFoundError("Billet non valable")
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


def cancel_reservation(reservation_id: int, **extra) -> None:
    """Annule une réservation et libère la place. `extra` complète l'événement (ex. `reason`)."""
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
        data = reservation_event(Reservation.model_validate(row), parking.name, **extra)
        outbox.add_event(db, RESERVATION_CANCELLED, data)
        db.delete(row)
    cache.changed(parking_id)


def forget_old_requests() -> None:
    """Efface les clés de plus d'un jour : une demande n'est répétée que pendant quelques secondes."""
    limit = datetime.now(timezone.utc) - timedelta(days=1)
    with Session.begin() as db:
        db.execute(delete(ReservationRequestRow).where(ReservationRequestRow.created_at < limit))
