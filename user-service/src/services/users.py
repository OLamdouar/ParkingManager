"""Logique métier des utilisateurs."""
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from src.db import Session, paginate
from src.errors import ConflictError, NotFoundError
from src.models import UserRow
from src.schemas import User, UserIn, UserUpdate
from src.services import outbox

# L'unicité de l'email est garantie par la base, même avec des requêtes simultanées.
EMAIL_TAKEN = "Email déjà utilisé"


def create_user(data: UserIn) -> User:
    try:
        with Session.begin() as db:
            row = UserRow(**data.model_dump())
            db.add(row)
            db.flush()
            return User.model_validate(row)
    except IntegrityError as exc:
        raise ConflictError(EMAIL_TAKEN) from exc


def list_users(limit: Optional[int] = None, offset: int = 0) -> list[User]:
    with Session() as db:
        query = paginate(select(UserRow).order_by(UserRow.id), limit, offset)
        return [User.model_validate(row) for row in db.scalars(query)]


def get_user(user_id: int) -> User:
    with Session() as db:
        row = db.get(UserRow, user_id)
        if row is None:
            raise NotFoundError("Utilisateur introuvable")
        return User.model_validate(row)


def update_user(user_id: int, data: UserUpdate) -> User:
    try:
        with Session.begin() as db:
            row = db.get(UserRow, user_id)
            if row is None:
                raise NotFoundError("Utilisateur introuvable")
            for field, value in data.model_dump(exclude_unset=True).items():
                setattr(row, field, value)
            db.flush()
            return User.model_validate(row)
    except IntegrityError as exc:
        raise ConflictError(EMAIL_TAKEN) from exc


def delete_user(user_id: int) -> None:
    """Supprime l'utilisateur ; la base supprime aussi ses véhicules (ON DELETE CASCADE).

    L'événement prévient le service Parkings, qui annule ses réservations.
    """
    with Session.begin() as db:
        if db.execute(delete(UserRow).where(UserRow.id == user_id)).rowcount == 0:
            raise NotFoundError("Utilisateur introuvable")
        outbox.add_event(db, "user.deleted", {"user_id": user_id})
