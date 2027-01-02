from typing import Annotated, Optional

from fastapi import APIRouter, Cookie, Request, Response

from src import config, rate_limit
from src.routes.common import errors
from src.schemas import Challenge, Login, Registration, User
from src.services import accounts as service
from src.services import proof

router = APIRouter(prefix="/auth", tags=["auth"])

SessionCookie = Annotated[Optional[str], Cookie(include_in_schema=False)]


def _set_cookie(response: Response, name: str, value: str, max_age: int, path: str) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        path=path,
        secure=config.COOKIE_SECURE,
        httponly=True,  # illisible en JavaScript : un script malveillant ne peut pas le voler
        samesite="strict",  # jamais envoyé par un autre site
    )


def _send_access(response: Response, user: User) -> None:
    _set_cookie(
        response, "access_token", service.access_token(user), config.ACCESS_TTL, config.COOKIE_PATH
    )


def _send_session(response: Response, token: str) -> None:
    path = config.COOKIE_PATH.rstrip("/") + "/auth"  # envoyé seulement à ces routes
    _set_cookie(response, "session_token", token, config.SESSION_TTL, path)


def forget(response: Response) -> None:
    response.delete_cookie("access_token", path=config.COOKIE_PATH)
    response.delete_cookie("session_token", path=config.COOKIE_PATH.rstrip("/") + "/auth")


def _connect(response: Response, user: User) -> User:
    _send_session(response, service.open_session(user.id))
    _send_access(response, user)
    return user


@router.get("/challenge", summary="Calcul à faire avant de créer un compte (anti-robots)")
def get_challenge() -> Challenge:
    return Challenge(**proof.new_challenge())


@router.post(
    "/register",
    status_code=201,
    summary="Créer un compte et se connecter",
    responses=errors(
        {403: "Calcul anti-robots absent ou faux", 409: "Email déjà utilisé", 429: "Trop d'inscriptions"}
    ),
)
def register(data: Registration, request: Request, response: Response) -> User:
    rate_limit.check("register", rate_limit.address(request), config.REGISTER_LIMIT)
    proof.check(data.proof.challenge, data.proof.solution)
    return _connect(response, service.register(data))


@router.post(
    "/login",
    summary="Se connecter",
    responses=errors({401: "Email ou mot de passe incorrect", 429: "Trop d'essais"}),
)
def log_in(data: Login, request: Request, response: Response) -> User:
    """Répond avec deux cookies : un jeton de 15 minutes, et une session de 30 jours qui le renouvelle."""
    rate_limit.check("login", rate_limit.address(request), config.LOGIN_LIMIT)
    return _connect(response, service.log_in(data))


@router.post(
    "/refresh",
    summary="Renouveler le jeton, sans redemander le mot de passe",
    responses=errors({401: "Session expirée"}),
)
def refresh(response: Response, session_token: SessionCookie = None) -> User:
    user = service.renew_session(session_token)
    _send_session(response, session_token)
    _send_access(response, user)
    return user


@router.post("/logout", status_code=204, summary="Se déconnecter")
def log_out(response: Response, session_token: SessionCookie = None) -> None:
    service.close_session(session_token)
    forget(response)
