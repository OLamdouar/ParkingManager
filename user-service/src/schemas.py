"""Modèles Pydantic : corps des requêtes et des réponses."""
import re
from enum import Enum

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class VehicleType(str, Enum):
    car = "car"
    motorcycle = "motorcycle"


class UserIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("email invalide")
        return v


class User(UserIn):
    id: int


class VehicleIn(BaseModel):
    plate: str = Field(min_length=3, max_length=15)
    vehicle_type: VehicleType

    @field_validator("plate")
    @classmethod
    def normalize_plate(cls, v: str) -> str:
        return v.strip().upper()


class Vehicle(VehicleIn):
    id: int
    user_id: int
