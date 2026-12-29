"""Tables de la base du service Parkings."""
from sqlalchemy import Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.db import Base
from src.schemas import SpotStatus, VehicleType


def _enum(enum_class, name: str) -> Enum:
    return Enum(enum_class, name=name, native_enum=False, create_constraint=True)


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
