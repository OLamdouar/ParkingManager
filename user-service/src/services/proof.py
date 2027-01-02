"""Preuve de travail : rend coûteuse la création de comptes en série.

Le navigateur cherche un nombre tel que SHA-256(question + nombre) commence par PROOF_BITS zéros.
Il n'y a pas de raccourci : il doit en essayer des dizaines de milliers. Ici, un seul calcul suffit
pour vérifier. C'est imperceptible pour une inscription, et long pour dix mille.

Cela prouve qu'un calcul a été fait, pas que le visiteur est humain.
"""
import hashlib
import logging
import time
import uuid
from functools import lru_cache

import jwt
import redis
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from src import config, rate_limit
from src.auth import ALGORITHM
from src.errors import ForbiddenError
from src.services.accounts import private_key

logger = logging.getLogger("user")

ISSUER = "user-service/proof"  # différent des jetons de connexion : l'un ne peut pas servir d'autre


@lru_cache
def _key():
    return load_pem_private_key(private_key(), password=None)


def new_challenge() -> dict:
    """Question signée : rien à garder en mémoire, et n'importe quel pod peut la vérifier."""
    claims = {"iss": ISSUER, "jti": uuid.uuid4().hex, "exp": int(time.time()) + config.PROOF_TTL}
    return {
        "challenge": jwt.encode(claims, _key(), algorithm=ALGORITHM),
        "bits": config.PROOF_BITS,
    }


def _solved(challenge: str, solution: int) -> bool:
    digest = hashlib.sha256(f"{challenge}{solution}".encode()).digest()
    return int.from_bytes(digest) >> (256 - config.PROOF_BITS) == 0


def check(challenge: str, solution: int) -> None:
    if not config.PROOF_BITS:
        return
    refused = ForbiddenError("Vérification anti-robot échouée. Rechargez la page, puis réessayez")
    try:
        claims = jwt.decode(
            challenge,
            _key().public_key(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["exp", "iss", "jti"]},
        )
    except jwt.InvalidTokenError as exc:
        raise refused from exc
    if not _solved(challenge, solution):
        raise refused
    try:
        # Chaque réponse ne sert qu'une fois
        first = rate_limit.client.set(f"proof:{claims['jti']}", 1, nx=True, ex=config.PROOF_TTL)
    except redis.RedisError as exc:
        logger.warning("Preuve déjà utilisée ? Non vérifié : %s", exc)
        return
    if not first:
        raise refused
