"""Modèles Pydantic : corps des requêtes et des réponses."""
from enum import Enum

from pydantic import BaseModel, Field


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
