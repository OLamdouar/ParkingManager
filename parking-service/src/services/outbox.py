"""Boîte d'envoi (outbox) : aucun événement perdu, même si Redis est arrêté.

L'événement est enregistré dans la base, dans la même transaction que la modification qu'il
annonce : les deux sont enregistrés, ou aucun. Un thread l'envoie ensuite à Redis, et réessaie
tant que Redis ne répond pas.

Si le service s'arrête juste après l'envoi, l'événement est envoyé une deuxième fois : son
`event_id` permet au destinataire de reconnaître un doublon.
"""
import logging
import threading
import uuid
from datetime import datetime, timezone

import redis
from sqlalchemy import delete, event, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DbSession

from src import config
from src.clients import event_bus
from src.db import Session
from src.models import OutboxRow

logger = logging.getLogger("parking")

BATCH_SIZE = 100
_new_event = threading.Event()  # réveille le thread d'envoi sans attendre OUTBOX_POLL_DELAY


def add_event(db: DbSession, event_type: str, data: dict) -> None:
    """Enregistre l'événement dans la transaction en cours."""
    db.add(
        OutboxRow(
            payload={
                "event_id": str(uuid.uuid4()),
                "event": event_type,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                **data,
            }
        )
    )
    event.listen(db, "after_commit", lambda _: _new_event.set(), once=True)


def publish_pending() -> int:
    """Envoie un lot d'événements en attente et renvoie leur nombre."""
    with Session.begin() as db:
        # Un seul pod envoie à la fois : les événements partent dans l'ordre
        if not db.scalar(text("SELECT pg_try_advisory_xact_lock(2)")):
            return 0
        rows = db.scalars(select(OutboxRow).order_by(OutboxRow.id).limit(BATCH_SIZE)).all()
        if rows:
            event_bus.publish([row.payload for row in rows])
            db.execute(delete(OutboxRow).where(OutboxRow.id.in_([row.id for row in rows])))
            logger.info("%s événement(s) publié(s)", len(rows))
        return len(rows)


def publish_forever(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        _new_event.clear()
        try:
            while publish_pending():
                pass
        except (redis.RedisError, SQLAlchemyError) as exc:
            logger.warning(
                "Événements en attente, nouvelle tentative dans %ss : %s",
                config.OUTBOX_RETRY_DELAY,
                exc,
            )
            stop_event.wait(config.OUTBOX_RETRY_DELAY)
        else:
            _new_event.wait(config.OUTBOX_POLL_DELAY)
