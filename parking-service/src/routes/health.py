from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Utilisé par Docker et Kubernetes (liveness/readiness probes)."""
    return {"status": "ok"}
