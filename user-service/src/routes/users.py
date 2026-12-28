from fastapi import APIRouter

from src.routes.common import Limit, Offset, errors, paginate
from src.schemas import User, UserIn, UserUpdate
from src.services import users as service

router = APIRouter(prefix="/users", tags=["users"])

NOT_FOUND = {404: "Utilisateur introuvable"}
EMAIL_TAKEN = {409: "Email déjà utilisé"}


@router.post("", status_code=201, summary="Créer un utilisateur", responses=errors(EMAIL_TAKEN))
def create_user(data: UserIn) -> User:
    return service.create_user(data)


@router.get("", summary="Lister les utilisateurs")
def list_users(limit: Limit = None, offset: Offset = 0) -> list[User]:
    return paginate(service.list_users(), limit, offset)


@router.get("/{user_id}", summary="Détail d'un utilisateur", responses=errors(NOT_FOUND))
def get_user(user_id: int) -> User:
    return service.get_user(user_id)


@router.patch(
    "/{user_id}",
    summary="Modifier le nom ou l'email",
    responses=errors({**NOT_FOUND, **EMAIL_TAKEN}),
)
def update_user(user_id: int, data: UserUpdate) -> User:
    return service.update_user(user_id, data)


@router.delete(
    "/{user_id}",
    status_code=204,
    summary="Supprimer un utilisateur et ses véhicules",
    responses=errors(NOT_FOUND),
)
def delete_user(user_id: int) -> None:
    service.delete_user(user_id)
