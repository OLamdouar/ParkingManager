"""Logique métier des utilisateurs."""
from typing import Optional

from src import store
from src.errors import ConflictError, NotFoundError
from src.schemas import User, UserIn, UserUpdate


def _check_email_available(email: str, ignore_user_id: Optional[int] = None) -> None:
    if any(u.email == email and u.id != ignore_user_id for u in store.users.values()):
        raise ConflictError("Email déjà utilisé")


def create_user(data: UserIn) -> User:
    with store.lock:
        _check_email_available(data.email)
        user = User(id=next(store.user_ids), **data.model_dump())
        store.users[user.id] = user
        return user


def list_users() -> list[User]:
    with store.lock:
        return list(store.users.values())


def get_user(user_id: int) -> User:
    user = store.users.get(user_id)
    if user is None:
        raise NotFoundError("Utilisateur introuvable")
    return user


def update_user(user_id: int, data: UserUpdate) -> User:
    changes = data.model_dump(exclude_unset=True)
    with store.lock:
        user = get_user(user_id)
        if "email" in changes:
            _check_email_available(changes["email"], ignore_user_id=user_id)
        store.users[user_id] = user.model_copy(update=changes)
        return store.users[user_id]


def delete_user(user_id: int) -> None:
    """Supprime l'utilisateur et tous ses véhicules."""
    with store.lock:
        get_user(user_id)
        del store.users[user_id]
        for vid in [v.id for v in store.vehicles.values() if v.user_id == user_id]:
            del store.vehicles[vid]
