"""Connexion à la base PostgreSQL de ce service.

Chaque service a sa propre base et n'accède jamais à celle d'un autre : il passe
par son API (REST, gRPC) ou par les événements Redis.
"""
from typing import Optional

from sqlalchemy import Select, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from src import config

engine = create_engine(
    config.DATABASE_URL,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,  # remplace les connexions perdues (base redémarrée)
    connect_args={"connect_timeout": 3},
)
Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def create_tables() -> None:
    """Crée les tables manquantes. Ne modifie pas une table qui existe déjà."""
    from src import models  # noqa: F401  (déclare les tables)

    Base.metadata.create_all(engine)


def paginate(query: Select, limit: Optional[int], offset: int) -> Select:
    return query.limit(limit).offset(offset)
