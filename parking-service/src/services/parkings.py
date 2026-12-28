"""Logique métier des parkings."""
from src import store
from src.errors import NotFoundError
from src.schemas import (
    Availability,
    Parking,
    ParkingIn,
    ParkingUpdate,
    Spot,
    SpotCount,
    SpotStatus,
    VehicleType,
)


def _create_spots(parking: Parking) -> None:
    number = 1
    for vehicle_type, qty in (
        (VehicleType.car, parking.car_spots),
        (VehicleType.motorcycle, parking.motorcycle_spots),
    ):
        for _ in range(qty):
            spot_id = next(store.spot_ids)
            store.spots[spot_id] = Spot(
                id=spot_id,
                parking_id=parking.id,
                number=number,
                vehicle_type=vehicle_type,
            )
            number += 1


def create_parking(data: ParkingIn) -> Parking:
    """Crée un parking et génère ses places."""
    with store.lock:
        parking = Parking(id=next(store.parking_ids), **data.model_dump())
        store.parkings[parking.id] = parking
        _create_spots(parking)
        return parking


def list_parkings() -> list[Parking]:
    with store.lock:
        return list(store.parkings.values())


def get_parking(parking_id: int) -> Parking:
    parking = store.parkings.get(parking_id)
    if parking is None:
        raise NotFoundError("Parking introuvable")
    return parking


def update_parking(parking_id: int, data: ParkingUpdate) -> Parking:
    with store.lock:
        parking = get_parking(parking_id)
        store.parkings[parking_id] = parking.model_copy(
            update=data.model_dump(exclude_unset=True)
        )
        return store.parkings[parking_id]


def delete_parking(parking_id: int) -> None:
    """Supprime le parking, ses places et ses réservations."""
    with store.lock:
        get_parking(parking_id)
        del store.parkings[parking_id]
        for spot_id in [s.id for s in store.spots.values() if s.parking_id == parking_id]:
            del store.spots[spot_id]
        for res_id in [
            r.id for r in store.reservations.values() if r.parking_id == parking_id
        ]:
            del store.reservations[res_id]


def get_availability(parking_id: int) -> Availability:
    summary = {t: SpotCount() for t in VehicleType}
    with store.lock:
        get_parking(parking_id)
        for s in store.spots.values():
            if s.parking_id == parking_id:
                summary[s.vehicle_type].total += 1
                if s.status == SpotStatus.free:
                    summary[s.vehicle_type].free += 1
    return Availability(parking_id=parking_id, availability=summary)
