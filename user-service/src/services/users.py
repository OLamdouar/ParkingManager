"""Logique métier des utilisateurs."""
from src import store
from src.errors import ConflictError, NotFoundError
from src.schemas import User, UserIn


def create_user(data: UserIn) -> User:
    with store.lock:
        if any(u.email == data.email for u in store.users.values()):
            raise ConflictError("Email déjà utilisé")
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


def delete_user(user_id: int) -> None:
    """Supprime l'utilisateur et tous ses véhicules."""
    with store.lock:
        get_user(user_id)
        del store.users[user_id]
        for vid in [v.id for v in store.vehicles.values() if v.user_id == user_id]:
            del store.vehicles[vid]
