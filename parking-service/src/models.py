"""Tables de la base du service Parkings."""
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base
from src.schemas import SpotStatus, VehicleType


def _enum(enum_class, name: str) -> Enum:
    return Enum(enum_class, name=name, native_enum=False, create_constraint=True)


# 12 caractères au hasard (48 bits) : impossible à deviner, contrairement au numéro de réservation.
# Créé par la base : les réservations faites avant cette colonne en reçoivent un aussi.
NEW_CODE = "upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))"


class ParkingRow(Base):
    __tablename__ = "parkings"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(String(200))
    car_spots: Mapped[int]
    motorcycle_spots: Mapped[int]


class SpotRow(Base):
    __tablename__ = "spots"
    __table_args__ = (UniqueConstraint("parking_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    parking_id: Mapped[int] = mapped_column(ForeignKey("parkings.id", ondelete="CASCADE"))
    number: Mapped[int]
    vehicle_type: Mapped[VehicleType] = mapped_column(_enum(VehicleType, "spot_vehicle_type"))
    status: Mapped[SpotStatus] = mapped_column(
        _enum(SpotStatus, "spot_status"), default=SpotStatus.free
    )


class ReservationRow(Base):
    """Réservations en cours : une seule par place et une seule par véhicule."""

    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(primary_key=True)
    parking_id: Mapped[int] = mapped_column(
        ForeignKey("parkings.id", ondelete="CASCADE"), index=True
    )
    spot_id: Mapped[int] = mapped_column(ForeignKey("spots.id", ondelete="CASCADE"), unique=True)
    spot_number: Mapped[int]
    # L'utilisateur et le véhicule sont dans la base d'un autre service : pas de clé
    # étrangère possible. Ils sont vérifiés par gRPC au moment de la réservation, et la
    # plaque est copiée ici pour ne pas dépendre de cet autre service à la lecture.
    user_id: Mapped[int] = mapped_column(index=True)
    vehicle_id: Mapped[int] = mapped_column(unique=True)
    plate: Mapped[str] = mapped_column(String(15))
    vehicle_type: Mapped[VehicleType] = mapped_column(
        _enum(VehicleType, "reservation_vehicle_type")
    )
    code: Mapped[str] = mapped_column(String(12), unique=True, server_default=text(NEW_CODE))


class ReservationRequestRow(Base):
    """Demandes déjà traitées : la même demande envoyée deux fois donne le même résultat."""

    __tablename__ = "reservation_requests"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    reservation: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class OutboxRow(Base):
    """Événements à envoyer à Redis (voir services/outbox.py)."""

    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB)
