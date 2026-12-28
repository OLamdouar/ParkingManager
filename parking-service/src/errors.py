"""Erreurs métier, traduites en réponses HTTP à un seul endroit.

Les modules de `services/` et `clients/` lèvent ces erreurs sans rien connaître de HTTP.
"""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class ServiceError(Exception):
    status_code = 500

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(ServiceError):
    status_code = 404


class ConflictError(ServiceError):
    status_code = 409


class UpstreamError(ServiceError):
    """Un autre service a répondu de façon inattendue."""

    status_code = 502


class UpstreamUnavailableError(ServiceError):
    """Un autre service est injoignable."""

    status_code = 503


def _handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ServiceError, _handle_service_error)
