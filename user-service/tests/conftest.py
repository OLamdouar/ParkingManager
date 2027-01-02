"""Les tests utilisent un vrai PostgreSQL : docker compose up -d user-db

Ils ont leur propre base (suffixe _test), donc les données de développement
ne sont jamais touchées.
"""
import os

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import make_url, text

TEST_URL = make_url(
    os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://user_service:dev@127.0.0.1:5433/users_test")
)
os.environ["RATE_LIMITS"] = "off"  # activées seulement dans test_robots.py
os.environ["PROOF_BITS"] = "0"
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
