"""Modèles Pydantic : corps des requêtes et des réponses."""
import re
from enum import Enum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(v: str) -> str:
    v = v.strip().lower()
    if not EMAIL_RE.match(v):
        raise ValueError("email invalide")
    return v


Name = Annotated[str, Field(min_length=1, max_length=100)]
Email = Annotated[str, Field(max_length=200), AfterValidator(_normalize_email)]


class VehicleType(str, Enum):
    car = "car"
    motorcycle = "motorcycle"


class UserIn(BaseModel):
    name: Name
    email: Email


class UserUpdate(BaseModel):
    """Champs modifiables ; ceux qui sont absents restent inchangés."""

    name: Name = None
    email: Email = None


class Challenge(BaseModel):
    challenge: str
    bits: int


class Proof(BaseModel):
    """Réponse du navigateur à un `Challenge` (voir services/proof.py)."""

    challenge: str = Field(default="", max_length=1000)
    solution: int = Field(default=0, ge=0, le=2**53)


class Registration(UserIn):
    password: str = Field(min_length=10, max_length=200)
    proof: Proof = Proof()


class Login(BaseModel):
    email: Email
    password: str = Field(max_length=200)


class User(UserIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_admin: bool = False


class VehicleIn(BaseModel):
    plate: str = Field(min_length=3, max_length=15)
    vehicle_type: VehicleType

    @field_validator("plate")
    @classmethod
    def normalize_plate(cls, v: str) -> str:
        return v.strip().upper()


class Vehicle(VehicleIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
