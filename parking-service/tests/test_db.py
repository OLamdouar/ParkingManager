"""Connexions à la base."""
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event, text

from src.db import Session, engine


def test_connections_are_kept_under_load():
    """Ouvrir une connexion coûte bien plus cher qu'une lecture : elles doivent resservir."""
    opened = []

    def count(*_):
        opened.append(1)

    def read(_):
        with Session() as db:
            db.execute(text("SELECT pg_sleep(0.002)"))

    engine.dispose()
    event.listen(engine, "connect", count)
    try:
        with ThreadPoolExecutor(40) as threads:  # autant que FastAPI
            for _ in range(20):  # par vagues, comme les vraies demandes
                list(threads.map(read, range(40)))
    finally:
        event.remove(engine, "connect", count)
    assert len(opened) <= engine.pool.size()
