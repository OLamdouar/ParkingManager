"""Les tests utilisent un vrai PostgreSQL : docker compose up -d parking-db

Ils ont leur propre base (suffixe _test), donc les données de développement
ne sont jamais touchées.
"""
import os
import uuid

import psycopg
import pytest
import redis
from psycopg import sql
from sqlalchemy import make_url, text

TEST_URL = make_url(
    os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://parking_service:dev@127.0.0.1:5434/parkings_test")
)
os.environ["RATE_LIMITS"] = "off"  # activées seulement dans test_robots.py
os.environ["DATABASE_URL"] = TEST_URL.render_as_string(hide_password=False)

import tests.login  # noqa: E402,F401  (clé de test, avant src.config)
from src.db import Base, create_tables, engine  # noqa: E402  (après DATABASE_URL)


@pytest.fixture(scope="session", autouse=True)
def database():
    assert TEST_URL.database.endswith("_test"), "les tests vident la base : utiliser une base _test"
    admin_url = TEST_URL.set(drivername="postgresql", database="postgres")
    with psycopg.connect(
        admin_url.render_as_string(hide_password=False), autocommit=True, connect_timeout=3
    ) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", [TEST_URL.database]
        ).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEST_URL.database)))
    Base.metadata.drop_all(engine)
    create_tables()
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def empty_tables(database):
    tables = ", ".join(Base.metadata.tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def saved_events():
    """Événements en attente d'envoi à Redis."""
    from src.db import Session
    from src.models import OutboxRow

    def read():
        with Session() as db:
            return [row.payload for row in db.query(OutboxRow).order_by(OutboxRow.id)]

    return read


@pytest.fixture
def redis_server(monkeypatch):
    """Vrai Redis : docker compose up -d redis. Chaque test a son propre stream, effacé à la fin."""
    from src import config

    url = os.getenv("TEST_REDIS_URL", "redis://127.0.0.1:6379/0")

    def connect():
        return redis.Redis.from_url(url, decode_responses=True, socket_timeout=5)

    stream = f"test-{uuid.uuid4()}"
    monkeypatch.setattr(config, "EVENT_SOURCE_STREAM", stream)
    monkeypatch.setattr(config, "RECONNECT_DELAY", 0.05)
    monkeypatch.setattr(config, "BLOCK_MS", 50)
    connect().ping()
    yield connect
    connect().delete(stream)
