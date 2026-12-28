"""Éléments partagés par les routes : pagination et documentation des erreurs."""
from typing import Annotated, Optional

from fastapi import Query
from pydantic import BaseModel

# Sans `limit`, toute la liste est renvoyée.
Limit = Annotated[
    Optional[int], Query(ge=1, le=1000, description="Nombre maximum d'éléments renvoyés")
]
Offset = Annotated[int, Query(ge=0, description="Nombre d'éléments à ignorer")]


def paginate(items: list, limit: Optional[int], offset: int) -> list:
    return items[offset:][:limit]


class ErrorResponse(BaseModel):
    detail: str


def errors(descriptions: dict[int, str]) -> dict:
    """Décrit dans /docs les erreurs qu'une route peut renvoyer."""
    return {
        code: {"model": ErrorResponse, "description": text}
        for code, text in descriptions.items()
    }
