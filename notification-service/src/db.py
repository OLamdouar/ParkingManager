"""Connexion à la base PostgreSQL de ce service.

Chaque service a sa propre base et n'accède jamais à celle d'un autre : il passe
par son API (REST, gRPC) ou par les événements Redis.
"""
from typing import Optional

from sqlalchemy import Select, create_engine, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from src import config

engine = create_engine(
    config.DATABASE_URL,
    # Toutes les connexions restent ouvertes. Avec `max_overflow`, celles en plus seraient fermées
    # après chaque usage, et en rouvrir une coûte bien plus cher à la base qu'une lecture.
    pool_size=20,
    max_overflow=0,
    pool_pre_ping=True,  # remplace les connexions perdues (base redémarrée)
    # Répondre une erreur avant la limite de 5 secondes de l'interface
    connect_args={"connect_timeout": 2},
)
Session = sessionmaker(engine, expire_on_commit=False)

# Connexion réservée à la readiness probe : elle répond même si toutes les autres sont occupées
ping_engine = create_engine(
    config.DATABASE_URL,
    pool_size=1,
    max_overflow=1,
    pool_timeout=2,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 2},
)


class Base(DeclarativeBase):
    pass


# Colonnes ajoutées après la première version : create_all ne modifie pas une table existante
UPGRADES = (
    "ALTER TABLE notifications ADD COLUMN IF NOT EXISTS event_id UUID",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_notifications_event_id ON notifications (event_id)",
)


def create_tables() -> None:
    """Crée les tables manquantes et ajoute les nouvelles colonnes, sans perdre de données."""
    from src import models  # noqa: F401  (déclare les tables)

    with engine.begin() as connection:
        # Plusieurs pods peuvent démarrer en même temps : un seul à la fois crée les tables.
        # Le verrou est libéré à la fin de la transaction.
        connection.execute(text("SELECT pg_advisory_xact_lock(1)"))
        Base.metadata.create_all(connection)
        for statement in UPGRADES:
            connection.execute(text(statement))


def ping() -> None:
    """Lève OperationalError si la base ne répond pas."""
    with ping_engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def paginate(query: Select, limit: Optional[int], offset: int) -> Select:
    return query.limit(limit).offset(offset)
