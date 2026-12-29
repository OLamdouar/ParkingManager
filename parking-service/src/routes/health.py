import asyncio

from fastapi import APIRouter

from src.db import ping
from src.routes.common import errors

router = APIRouter(tags=["health"])


# `async` : la réponse ne dépend pas des threads occupés par les autres requêtes. Un service
# très chargé mais vivant n'est donc pas redémarré.
@router.get("/health", summary="Le service est démarré")
async def health() -> dict[str, str]:
    """Liveness probe de Kubernetes : en cas d'échec, le pod est redémarré."""
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Le service peut répondre aux requêtes",
    responses=errors({503: "Base de données indisponible"}),
)
async def ready() -> dict[str, str]:
    """Readiness probe de Kubernetes : en cas d'échec, le pod ne reçoit plus de requêtes."""
    await asyncio.to_thread(ping)
    return {"status": "ok"}
