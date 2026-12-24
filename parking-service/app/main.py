"""Service Parkings : gère les parkings, leurs places (voiture / moto) et les réservations.

Stockage en mémoire pour l'instant. Il sera remplacé plus tard par la
base de données (le reste de l'API ne changera pas).

Pour réserver une place, ce service appelle le service Utilisateurs en REST
afin de vérifier que l'utilisateur et son véhicule existent.
"""
import json
import logging
import os
import threading
from datetime import datetime, timezone
from enum import Enum
from itertools import count
from typing import Optional

import httpx
import redis
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s: %(message)s")
logger = logging.getLogger("parking")

# Adresse du service Utilisateurs. Dans Kubernetes : http://user-service:8001
USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://localhost:8001")
USER_SERVICE_TIMEOUT = float(os.getenv("USER_SERVICE_TIMEOUT", "3"))

# Redis sert de bus d'événements. Dans Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

app = FastAPI(title="Parking Service", version="1.2.0")

# Événements publiés par ce service (un canal Redis par type d'événement)
EVENT_RESERVATION_CREATED = "reservation.created"
EVENT_RESERVATION_CANCELLED = "reservation.cancelled"


class VehicleType(str, Enum):
    car = "car"
    motorcycle = "motorcycle"


class SpotStatus(str, Enum):
    free = "free"
    occupied = "occupied"
    reserved = "reserved"


class ParkingIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=200)
    car_spots: int = Field(ge=0, le=1000, default=0)
    motorcycle_spots: int = Field(ge=0, le=1000, default=0)


class Parking(ParkingIn):
    id: int


class Spot(BaseModel):
    id: int
    parking_id: int
    number: int
    vehicle_type: VehicleType
    status: SpotStatus = SpotStatus.free


class SpotStatusUpdate(BaseModel):
    status: SpotStatus


class ReservationIn(BaseModel):
    user_id: int
    vehicle_id: int


class Reservation(BaseModel):
    id: int
    parking_id: int
    spot_id: int
    spot_number: int
    user_id: int
    vehicle_id: int
    plate: str
    vehicle_type: VehicleType


_parking_ids = count(1)
_spot_ids = count(1)
_reservation_ids = count(1)
parkings: dict[int, Parking] = {}
spots: dict[int, Spot] = {}
reservations: dict[int, Reservation] = {}

# Verrou : empêche deux requêtes simultanées d'obtenir la même place
# (sinon deux utilisateurs pourraient réserver la dernière place en même temps).
_reserve_lock = threading.Lock()


def _create_spots(parking: Parking) -> None:
    number = 1
    for vehicle_type, qty in (
        (VehicleType.car, parking.car_spots),
        (VehicleType.motorcycle, parking.motorcycle_spots),
    ):
        for _ in range(qty):
            spot_id = next(_spot_ids)
            spots[spot_id] = Spot(
                id=spot_id,
                parking_id=parking.id,
                number=number,
                vehicle_type=vehicle_type,
            )
            number += 1


def _get_parking(parking_id: int) -> Parking:
    if parking_id not in parkings:
        raise HTTPException(status_code=404, detail="Parking introuvable")
    return parkings[parking_id]


def fetch_user_vehicles(user_id: int) -> list[dict]:
    """Appel REST au service Utilisateurs : GET /users/{id}/vehicles."""
    try:
        response = httpx.get(
            f"{USER_SERVICE_URL}/users/{user_id}/vehicles",
            timeout=USER_SERVICE_TIMEOUT,
        )
    except httpx.RequestError:
        raise HTTPException(status_code=503, detail="Service Utilisateurs indisponible")
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    if response.status_code != 200:
        raise HTTPException(
            status_code=502, detail="Réponse inattendue du service Utilisateurs"
        )
    return response.json()


_redis_client: Optional[redis.Redis] = None


def _get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(
            REDIS_URL, socket_connect_timeout=1, socket_timeout=1
        )
    return _redis_client


def publish_event(event_type: str, data: dict) -> None:
    """Publie un événement sur Redis (canal = type de l'événement).

    Si Redis est indisponible, on journalise l'erreur mais on ne fait pas échouer
    la réservation : le service Parkings doit continuer à fonctionner sans les
    notifications.
    """
    payload = {
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **data,
    }
    try:
        receivers = _get_redis().publish(event_type, json.dumps(payload))
        logger.info("Événement %s publié (%s abonné(s))", event_type, receivers)
    except redis.RedisError as exc:
        logger.warning("Événement %s non publié (Redis indisponible) : %s", event_type, exc)


def _event_data(reservation: "Reservation") -> dict:
    parking = parkings.get(reservation.parking_id)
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


@app.get("/health")
def health() -> dict:
    """Utilisé par Docker et Kubernetes (liveness/readiness probes)."""
    return {"status": "ok"}


@app.post("/parkings", response_model=Parking, status_code=201)
def create_parking(data: ParkingIn) -> Parking:
    parking = Parking(id=next(_parking_ids), **data.model_dump())
    parkings[parking.id] = parking
    _create_spots(parking)
    return parking


@app.get("/parkings", response_model=list[Parking])
def list_parkings() -> list[Parking]:
    return list(parkings.values())


@app.get("/parkings/{parking_id}", response_model=Parking)
def get_parking(parking_id: int) -> Parking:
    return _get_parking(parking_id)


@app.delete("/parkings/{parking_id}", status_code=204)
def delete_parking(parking_id: int) -> None:
    _get_parking(parking_id)
    with _reserve_lock:
        del parkings[parking_id]
        for spot_id in [s.id for s in spots.values() if s.parking_id == parking_id]:
            del spots[spot_id]
        for res_id in [r.id for r in reservations.values() if r.parking_id == parking_id]:
            del reservations[res_id]


@app.get("/parkings/{parking_id}/spots", response_model=list[Spot])
def list_spots(
    parking_id: int,
    vehicle_type: Optional[VehicleType] = Query(default=None),
    status: Optional[SpotStatus] = Query(default=None),
) -> list[Spot]:
    _get_parking(parking_id)
    result = [s for s in spots.values() if s.parking_id == parking_id]
    if vehicle_type:
        result = [s for s in result if s.vehicle_type == vehicle_type]
    if status:
        result = [s for s in result if s.status == status]
    return result


@app.get("/parkings/{parking_id}/availability")
def availability(parking_id: int) -> dict:
    _get_parking(parking_id)
    summary = {t.value: {"total": 0, "free": 0} for t in VehicleType}
    for s in spots.values():
        if s.parking_id == parking_id:
            summary[s.vehicle_type.value]["total"] += 1
            if s.status == SpotStatus.free:
                summary[s.vehicle_type.value]["free"] += 1
    return {"parking_id": parking_id, "availability": summary}


@app.patch("/spots/{spot_id}", response_model=Spot)
def update_spot_status(spot_id: int, data: SpotStatusUpdate) -> Spot:
    if spot_id not in spots:
        raise HTTPException(status_code=404, detail="Place introuvable")
    spots[spot_id].status = data.status
    return spots[spot_id]


@app.post(
    "/parkings/{parking_id}/reservations",
    response_model=Reservation,
    status_code=201,
)
def create_reservation(parking_id: int, data: ReservationIn) -> Reservation:
    """Réserve une place libre du bon type pour le véhicule d'un utilisateur."""
    _get_parking(parking_id)

    # 1. Appel REST au service Utilisateurs (fait avant de prendre le verrou,
    #    pour ne pas bloquer les autres réservations pendant l'appel réseau).
    vehicles = fetch_user_vehicles(data.user_id)
    vehicle = next((v for v in vehicles if v["id"] == data.vehicle_id), None)
    if vehicle is None:
        raise HTTPException(
            status_code=404, detail="Véhicule introuvable pour cet utilisateur"
        )
    vehicle_type = VehicleType(vehicle["vehicle_type"])

    # 2. Choix et réservation de la place : section critique protégée par le verrou.
    with _reserve_lock:
        if parking_id not in parkings:
            raise HTTPException(status_code=404, detail="Parking introuvable")
        if any(r.vehicle_id == data.vehicle_id for r in reservations.values()):
            raise HTTPException(
                status_code=409, detail="Ce véhicule a déjà une réservation"
            )
        spot = next(
            (
                s
                for s in spots.values()
                if s.parking_id == parking_id
                and s.vehicle_type == vehicle_type
                and s.status == SpotStatus.free
            ),
            None,
        )
        if spot is None:
            raise HTTPException(
                status_code=409,
                detail=f"Aucune place {vehicle_type.value} libre dans ce parking",
            )
        spot.status = SpotStatus.reserved
        reservation = Reservation(
            id=next(_reservation_ids),
            parking_id=parking_id,
            spot_id=spot.id,
            spot_number=spot.number,
            user_id=data.user_id,
            vehicle_id=data.vehicle_id,
            plate=vehicle["plate"],
            vehicle_type=vehicle_type,
        )
        reservations[reservation.id] = reservation
        event = _event_data(reservation)

    # 3. Événement publié après la section critique (l'appel réseau ne bloque pas le verrou).
    publish_event(EVENT_RESERVATION_CREATED, event)
    return reservation


@app.get("/reservations", response_model=list[Reservation])
def list_reservations(user_id: Optional[int] = Query(default=None)) -> list[Reservation]:
    result = list(reservations.values())
    if user_id is not None:
        result = [r for r in result if r.user_id == user_id]
    return result


@app.delete("/reservations/{reservation_id}", status_code=204)
def cancel_reservation(reservation_id: int) -> None:
    """Annule une réservation et libère la place."""
    with _reserve_lock:
        reservation = reservations.pop(reservation_id, None)
        if reservation is None:
            raise HTTPException(status_code=404, detail="Réservation introuvable")
        if reservation.spot_id in spots:
            spots[reservation.spot_id].status = SpotStatus.free
        event = _event_data(reservation)
    publish_event(EVENT_RESERVATION_CANCELLED, event)
