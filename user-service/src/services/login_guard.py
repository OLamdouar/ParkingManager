"""Ralentit quelqu'un qui essaie des mots de passe au hasard.

Le nombre d'échecs est compté dans Redis, commun à tous les pods. Redis arrêté : la connexion
continue de fonctionner, sans cette limite.
"""
import hashlib
import logging

import redis

from src import config
from src.errors import TooManyRequestsError

logger = logging.getLogger("user")

_client = redis.Redis.from_url(config.REDIS_URL, socket_connect_timeout=0.5, socket_timeout=0.5)


def _key(email: str) -> str:
    return "login-failures:" + hashlib.sha256(email.encode()).hexdigest()


def check(email: str) -> None:
    try:
        failures = int(_client.get(_key(email)) or 0)
    except redis.RedisError as exc:
        logger.warning("Échecs de connexion non comptés : %s", exc)
        return
    if failures >= config.MAX_LOGIN_FAILURES:
        raise TooManyRequestsError("Trop d'essais pour ce compte. Réessayez dans quelques minutes")


def failed(email: str) -> None:
    try:
        with _client.pipeline() as pipe:
            pipe.incr(_key(email))
            pipe.expire(_key(email), config.LOGIN_FAILURE_WINDOW)
            pipe.execute()
    except redis.RedisError:
        pass  # déjà signalé par check()


def succeeded(email: str) -> None:
    try:
        _client.delete(_key(email))
    except redis.RedisError:
        pass
