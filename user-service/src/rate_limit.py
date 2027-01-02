"""Limite le nombre de demandes d'une même adresse ou d'un même compte.

Le même fichier est utilisé par user-service et parking-service. Les compteurs sont dans Redis,
communs à tous les pods : avec un compteur par pod, la limite serait multipliée par leur nombre.
C'est le Redis du cache, en mémoire. Celui des événements écrit tout sur le disque : pendant une
attaque, il répondrait trop tard et les limites ne serviraient plus.
Redis arrêté : les demandes passent, sans cette limite.
"""
import hashlib
import logging

import redis
from fastapi import Request

from src import config
from src.errors import TooManyRequestsError

logger = logging.getLogger("rate-limit")

client = redis.Redis.from_url(config.COUNTERS_URL, socket_connect_timeout=0.5, socket_timeout=0.5)


def address(request: Request) -> str:
    """Adresse IP du visiteur.

    La gateway ajoute l'adresse qu'elle voit à la fin de X-Forwarded-For. Ce qui précède vient du
    visiteur, qui peut écrire ce qu'il veut : seule la dernière adresse compte.
    """
    forwarded = request.headers.getlist("x-forwarded-for")
    if forwarded:
        return forwarded[-1].split(",")[-1].strip()
    return request.client.host if request.client else ""


def _wait(seconds: int) -> str:
    if seconds < 60:
        return "dans moins d'une minute"
    minutes = -(-seconds // 60)
    return f"dans {minutes} minute{'s' if minutes > 1 else ''}"


def check(action: str, who: object, limit: tuple[int, int]) -> None:
    """Compte une demande. Lève TooManyRequestsError au-delà de `limit` : (nombre, secondes)."""
    if not config.RATE_LIMITS:
        return
    maximum, window = limit
    # Une adresse IP est une donnée personnelle : Redis n'en garde qu'une empreinte
    key = f"rate:{action}:{hashlib.sha256(str(who).encode()).hexdigest()[:32]}"
    try:
        with client.pipeline() as pipe:  # tout ou rien : un compteur a toujours une fin
            pipe.incr(key)
            pipe.expire(key, window, nx=True)  # nx : insister ne prolonge pas l'attente
            pipe.ttl(key)
            count, _, left = pipe.execute()
    except redis.RedisError as exc:
        logger.warning("Demandes non limitées : %s", exc)
        return
    if count > maximum:
        raise TooManyRequestsError(f"Trop de demandes. Réessayez {_wait(left)}", retry_after=left)
