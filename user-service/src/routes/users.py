from fastapi import APIRouter

from src.schemas import User, UserIn
from src.services import users as service

router = APIRouter()


@router.post("/users", response_model=User, status_code=201)
def create_user(data: UserIn) -> User:
    return service.create_user(data)


@router.get("/users", response_model=list[User])
def list_users() -> list[User]:
    return service.list_users()


@router.get("/users/{user_id}", response_model=User)
def get_user(user_id: int) -> User:
    return service.get_user(user_id)


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int) -> None:
    service.delete_user(user_id)
