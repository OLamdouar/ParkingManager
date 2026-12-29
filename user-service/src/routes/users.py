from fastapi import APIRouter, Response

from src.auth import Admin, SignedIn, own_or_chosen
from src.routes.auth import forget
from src.routes.common import Limit, Offset, errors
from src.schemas import User, UserUpdate
from src.services import users as service

router = APIRouter(prefix="/users", tags=["users"])

NOT_FOUND = {404: "Utilisateur introuvable"}


@router.get("", summary="Lister les utilisateurs (administrateur)")
def list_users(caller: Admin, limit: Limit = None, offset: Offset = 0) -> list[User]:
    return service.list_users(limit, offset)


@router.get("/me", summary="Mon compte", responses=errors(NOT_FOUND))
def get_me(caller: SignedIn) -> User:
    return service.get_user(caller.id)


@router.get("/{user_id}", summary="Détail d'un utilisateur", responses=errors(NOT_FOUND))
def get_user(user_id: int, caller: SignedIn) -> User:
    return service.get_user(own_or_chosen(caller, user_id))


@router.patch(
    "/{user_id}",
    summary="Modifier le nom ou l'email",
    responses=errors({**NOT_FOUND, 409: "Email déjà utilisé"}),
)
def update_user(user_id: int, data: UserUpdate, caller: SignedIn) -> User:
    return service.update_user(own_or_chosen(caller, user_id), data)


@router.delete(
    "/{user_id}",
    status_code=204,
    summary="Supprimer un compte et ses véhicules",
    responses=errors({**NOT_FOUND, 409: "Compte administrateur"}),
)
def delete_user(user_id: int, caller: SignedIn, response: Response) -> None:
    service.delete_user(own_or_chosen(caller, user_id))
    if user_id == caller.id:
        forget(response)
