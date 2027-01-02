"""Modèles Pydantic : corps des requêtes et des réponses."""
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class VehicleType(str, Enum):
    car = "car"
    motorcycle = "motorcycle"


class SpotStatus(str, Enum):
    free = "free"
    occupied = "occupied"
    reserved = "reserved"


Name = Annotated[str, Field(min_length=1, max_length=100)]
Address = Annotated[str, Field(min_length=1, max_length=200)]


class ParkingIn(BaseModel):
    name: Name
    address: Address
    car_spots: int = Field(ge=0, le=1000, default=0)
    motorcycle_spots: int = Field(ge=0, le=1000, default=0)


class Parking(ParkingIn):
    model_config = ConfigDict(from_attributes=True)

    id: int


class ParkingUpdate(BaseModel):
    """Champs modifiables ; ceux qui sont absents restent inchangés.

    Le nombre de places n'est pas modifiable : des réservations peuvent y être liées.
    """

    name: Name = None
    address: Address = None


class SpotCount(BaseModel):
    total: int = 0
    free: int = 0


class Availability(BaseModel):
    parking_id: int
    availability: dict[VehicleType, SpotCount]


class Spot(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parking_id: int
    number: int
    vehicle_type: VehicleType
    status: SpotStatus = SpotStatus.free


class SpotStatusUpdate(BaseModel):
    status: SpotStatus


# Limite du type INTEGER de PostgreSQL
ExternalId = Annotated[int, Field(ge=1, le=2**31 - 1)]


class ReservationRequest(BaseModel):
    """Le véhicule à garer. La personne est celle qui est connectée."""

    vehicle_id: ExternalId


class ReservationIn(BaseModel):
    user_id: ExternalId
    vehicle_id: ExternalId


class Reservation(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parking_id: int
    spot_id: int
    spot_number: int
    user_id: int
    vehicle_id: int
    plate: str
    vehicle_type: VehicleType
    code: str = ""  # du billet. Vide : réponse gardée par une version plus ancienne
