"""Comptes et connexions."""
import hashlib
import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from src import config
from src.auth import ALGORITHM, ISSUER
from src.db import Session
from src.errors import ConflictError, UnauthorizedError
from src.models import SessionRow, UserRow
from src.schemas import Login, Registration, User
from src.services import login_guard
from src.services.users import EMAIL_TAKEN

logger = logging.getLogger("user")

# Argon2id, réglages recommandés par l'OWASP. Chaque calcul prend 19 Mio, que son thread garde
# ensuite pour lui : toujours les mêmes 2 threads, sinon les 40 qui répondent aux requêtes en
# garderaient 760 et le pod dépasserait sa limite.
_hasher = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
_workers = ThreadPoolExecutor(2, thread_name_prefix="password")


def _hash(password: str) -> str:
    return _workers.submit(_hasher.hash, password).result()


# Vérifiée quand l'email est inconnu : la réponse prend le même temps, et ne dit pas si le compte existe
_UNKNOWN = _hash(secrets.token_hex())


def _matches(password_hash: Optional[str], password: str) -> bool:
    try:
        _workers.submit(_hasher.verify, password_hash or _UNKNOWN, password).result()
        return password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def register(data: Registration) -> User:
    password_hash = _hash(data.password)
    try:
        with Session.begin() as db:
            row = UserRow(name=data.name, email=data.email, password_hash=password_hash)
            db.add(row)
            db.flush()
            return User.model_validate(row)
    except IntegrityError as exc:
        raise ConflictError(EMAIL_TAKEN) from exc


def log_in(data: Login) -> User:
    login_guard.check(data.email)
    with Session() as db:
        row = db.scalar(select(UserRow).where(UserRow.email == data.email))
    if not _matches(row.password_hash if row else None, data.password):
        login_guard.failed(data.email)
        raise UnauthorizedError("Email ou mot de passe incorrect")
    login_guard.succeeded(data.email)
    return User.model_validate(row)


def create_admin() -> None:
    """Crée le compte administrateur au premier démarrage. Un compte existant n'est jamais modifié."""
    if not config.ADMIN_EMAIL or not config.ADMIN_PASSWORD:
        return
    email = config.ADMIN_EMAIL.strip().lower()
    with Session.begin() as db:
        existing = db.scalar(select(UserRow).where(UserRow.email == email))
        if existing is None:
            # Un autre pod peut le créer au même moment
            db.execute(
                insert(UserRow)
                .values(
                    name="Administrateur",
                    email=email,
                    password_hash=_hash(config.ADMIN_PASSWORD),
                    is_admin=True,
                )
                .on_conflict_do_nothing(index_elements=["email"])
            )
        elif not existing.is_admin:
            logger.warning("Le compte administrateur prévu existe déjà, sans les droits")


@lru_cache
def _private_key() -> bytes:
    return Path(config.JWT_PRIVATE_KEY_FILE).read_bytes()


def access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "iss": ISSUER,
        "sub": str(user.id),
        "admin": user.is_admin,
        "iat": now,
        "exp": now + timedelta(seconds=config.ACCESS_TTL),
    }
    return jwt.encode(claims, _private_key(), algorithm=ALGORITHM)


def _token_hash(token: str) -> str:
    # Le jeton est long et aléatoire : une empreinte rapide suffit, contrairement à un mot de passe
    return hashlib.sha256(token.encode()).hexdigest()


def _expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=config.SESSION_TTL)


def open_session(user_id: int) -> str:
    """Enregistre l'appareil et renvoie son jeton de session."""
    token = secrets.token_urlsafe(32)
    with Session.begin() as db:
        db.execute(delete(SessionRow).where(SessionRow.expires_at < datetime.now(timezone.utc)))
        db.add(SessionRow(user_id=user_id, token_hash=_token_hash(token), expires_at=_expiry()))
    return token


def renew_session(token: Optional[str]) -> User:
    """Utilisateur de cette session, prolongée de 30 jours."""
    with Session.begin() as db:
        found = token and db.scalar(
            select(SessionRow).where(
                SessionRow.token_hash == _token_hash(token),
                SessionRow.expires_at > datetime.now(timezone.utc),
            )
        )
        if not found:
            raise UnauthorizedError("Session expirée")
        found.expires_at = _expiry()
        return User.model_validate(db.get(UserRow, found.user_id))


def close_session(token: Optional[str]) -> None:
    if token:
        with Session.begin() as db:
            db.execute(delete(SessionRow).where(SessionRow.token_hash == _token_hash(token)))
