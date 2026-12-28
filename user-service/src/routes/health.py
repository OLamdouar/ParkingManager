from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health", summary="État du service")
def health() -> dict[str, str]:
    """Utilisé par Docker et Kubernetes (liveness/readiness probes)."""
    return {"status": "ok"}
