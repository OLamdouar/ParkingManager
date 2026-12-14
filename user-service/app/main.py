"""Service Utilisateurs : gère les comptes et les véhicules (voiture / moto).

Stockage en mémoire pour l'instant. Il sera remplacé plus tard par la
base de données cloud (le reste de l'API ne changera pas).
"""
import re
from enum import Enum
from itertools import count

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

app = FastAPI(title="User Service", version="1.0.0")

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


_user_ids = count(1)
_vehicle_ids = count(1)
users: dict[int, User] = {}
vehicles: dict[int, Vehicle] = {}


def _get_user(user_id: int) -> User:
    if user_id not in users:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    return users[user_id]


@app.get("/health")
def health() -> dict:
    """Utilisé par Docker et Kubernetes (liveness/readiness probes)."""
    return {"status": "ok"}


@app.post("/users", response_model=User, status_code=201)
def create_user(data: UserIn) -> User:
    if any(u.email == data.email for u in users.values()):
        raise HTTPException(status_code=409, detail="Email déjà utilisé")
    user = User(id=next(_user_ids), **data.model_dump())
    users[user.id] = user
    return user


@app.get("/users", response_model=list[User])
def list_users() -> list[User]:
    return list(users.values())


@app.get("/users/{user_id}", response_model=User)
def get_user(user_id: int) -> User:
    return _get_user(user_id)


@app.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int) -> None:
    _get_user(user_id)
    del users[user_id]
    for vid in [v.id for v in vehicles.values() if v.user_id == user_id]:
        del vehicles[vid]


@app.post("/users/{user_id}/vehicles", response_model=Vehicle, status_code=201)
def add_vehicle(user_id: int, data: VehicleIn) -> Vehicle:
    _get_user(user_id)
    if any(v.plate == data.plate for v in vehicles.values()):
        raise HTTPException(status_code=409, detail="Plaque déjà enregistrée")
    vehicle = Vehicle(id=next(_vehicle_ids), user_id=user_id, **data.model_dump())
    vehicles[vehicle.id] = vehicle
    return vehicle


@app.get("/users/{user_id}/vehicles", response_model=list[Vehicle])
def list_vehicles(user_id: int) -> list[Vehicle]:
    _get_user(user_id)
    return [v for v in vehicles.values() if v.user_id == user_id]


@app.delete("/vehicles/{vehicle_id}", status_code=204)
def delete_vehicle(vehicle_id: int) -> None:
    if vehicle_id not in vehicles:
        raise HTTPException(status_code=404, detail="Véhicule introuvable")
    del vehicles[vehicle_id]
