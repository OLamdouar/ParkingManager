"""Client REST du service Utilisateurs."""
import httpx

from src import config
from src.errors import NotFoundError, UpstreamError, UpstreamUnavailableError


def fetch_user_vehicles(user_id: int) -> list[dict]:
    """Appel REST au service Utilisateurs : GET /users/{id}/vehicles."""
    try:
        response = httpx.get(
            f"{config.USER_SERVICE_URL}/users/{user_id}/vehicles",
            timeout=config.USER_SERVICE_TIMEOUT,
        )
    except httpx.RequestError as exc:
        raise UpstreamUnavailableError("Service Utilisateurs indisponible") from exc
    if response.status_code == 404:
        raise NotFoundError("Utilisateur introuvable")
    if response.status_code != 200:
        raise UpstreamError("Réponse inattendue du service Utilisateurs")
    return response.json()
