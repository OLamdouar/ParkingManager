"""Erreurs métier, traduites en réponses HTTP à un seul endroit.

Les modules de `services/` et `clients/` lèvent ces erreurs sans rien connaître de HTTP.
"""
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError

logger = logging.getLogger("parking")


class ServiceError(Exception):
    status_code = 500

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class UnauthorizedError(ServiceError):
    """Pas connecté, ou session expirée."""

    status_code = 401


class ForbiddenError(ServiceError):
    """Connecté, mais sans le droit de faire cette action."""

    status_code = 403


class NotFoundError(ServiceError):
    status_code = 404


class ConflictError(ServiceError):
    status_code = 409


class TooManyRequestsError(ServiceError):
    status_code = 429

    def __init__(self, detail: str, retry_after: int | None = None) -> None:
        super().__init__(detail)
        self.retry_after = retry_after


class UpstreamError(ServiceError):
    """Un autre service a répondu de façon inattendue."""

    status_code = 502


class UpstreamUnavailableError(ServiceError):
    """Un autre service est injoignable."""

    status_code = 503


def _handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
    wait = getattr(exc, "retry_after", None)
    headers = {"Retry-After": str(wait)} if wait else None
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=headers)


def _handle_database_down(request: Request, exc: OperationalError) -> JSONResponse:
    logger.error("Base de données indisponible : %s", exc.orig)
    return JSONResponse(status_code=503, content={"detail": "Base de données indisponible"})


def _handle_invalid_value(request: Request, exc: DataError) -> JSONResponse:
    """Valeur refusée par PostgreSQL, par exemple un identifiant trop grand."""
    return JSONResponse(status_code=422, content={"detail": "Valeur invalide"})


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ServiceError, _handle_service_error)
    app.add_exception_handler(OperationalError, _handle_database_down)
    app.add_exception_handler(DataError, _handle_invalid_value)
