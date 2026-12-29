"""Qui fait cette requête ? Le même fichier est utilisé par les trois services.

user-service signe un jeton (JWT) à la connexion, avec une clé privée qu'il est seul à avoir.
Les autres services le vérifient avec la clé publique, sans l'appeler : ils peuvent reconnaître
un jeton, mais pas en fabriquer. Le navigateur garde le jeton dans un cookie illisible en JavaScript.
"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Optional

import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import Cookie, Depends

from src import config
from src.errors import ForbiddenError, UnauthorizedError

ALGORITHM = "EdDSA"
ISSUER = "user-service"


@dataclass(frozen=True)
class Caller:
    """Personne connectée."""

    id: int
    admin: bool

    def can_see(self, user_id: Optional[int]) -> bool:
        return self.admin or self.id == user_id


@lru_cache
def _public_key():
    return load_pem_public_key(Path(config.JWT_PUBLIC_KEY_FILE).read_bytes())


def signed_in(access_token: Annotated[Optional[str], Cookie(include_in_schema=False)] = None) -> Caller:
    if not access_token:
        raise UnauthorizedError("Connexion nécessaire")
    try:
        claims = jwt.decode(
            access_token,
            _public_key(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["exp", "iss", "sub"]},
        )
    except jwt.InvalidTokenError as exc:  # expiré, modifié, ou signé par quelqu'un d'autre
        raise UnauthorizedError("Session expirée") from exc
    return Caller(id=int(claims["sub"]), admin=claims.get("admin") is True)


SignedIn = Annotated[Caller, Depends(signed_in)]


def _admin(caller: SignedIn) -> Caller:
    if not caller.admin:
        raise ForbiddenError("Réservé aux administrateurs")
    return caller


Admin = Annotated[Caller, Depends(_admin)]


def own_or_chosen(caller: Caller, user_id: Optional[int]) -> int:
    """Utilisateur dont on veut les données : soi-même, ou un autre pour un administrateur."""
    if user_id is None:
        return caller.id
    if not caller.can_see(user_id):
        raise ForbiddenError("Ces données appartiennent à quelqu'un d'autre")
    return user_id
