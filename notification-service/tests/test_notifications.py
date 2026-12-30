import json
import threading
import time
import uuid

import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from src import config
from src.db import create_tables, engine
from src.main import app
from src.routes import health
from src.services import listener
from src.services.listener import consume_forever
from src.services.notifications import handle_event, handle_events, list_notifications
from tests.login import as_user

client = TestClient(app, headers=as_user(1))  # sans "with" : le listener Redis n'est pas démarré dans les tests

CREATED = {
    "event": "reservation.created",
    "timestamp": "2026-12-24T10:00:00+00:00",
    "reservation_id": 1,
    "parking_id": 1,
    "parking_name": "Centre",
    "spot_number": 2,
    "user_id": 1,
    "plate": "AB-123-CD",
    "vehicle_type": "car",
}


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_created_event_becomes_a_notification():
    n = handle_event(json.dumps(CREATED))
    assert n is not None
    assert "confirmée" in n.message
    assert "Centre" in n.message and "AB-123-CD" in n.message
    assert client.get("/notifications").json()[0]["user_id"] == 1


def test_cancelled_event_message():
    data = {**CREATED, "event": "reservation.cancelled"}
    n = handle_event(json.dumps(data))
    assert "annulée" in n.message


def test_invalid_json_is_ignored():
    assert handle_event("pas du json") is None
    assert handle_event("[1, 2]") is None
    assert handle_event('{"user_id": "abc"}') is None
    assert list_notifications() == []


def test_filter_by_user():
    handle_event(json.dumps(CREATED))
    handle_event(json.dumps({**CREATED, "user_id": 2}))
    assert len(list_notifications()) == 2
    only_2 = client.get("/notifications", headers=as_user(2)).json()
    assert len(only_2) == 1 and only_2[0]["user_id"] == 2


def wait_for(condition, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_get_notification():
    n = handle_event(json.dumps(CREATED))
    assert client.get(f"/notifications/{n.id}").json() == n.model_dump()
    assert client.get("/notifications/999999").status_code == 404


def test_filter_by_event_and_pagination():
    for event in ("reservation.created", "reservation.cancelled", "reservation.created"):
        handle_event(json.dumps({**CREATED, "event": event}))
    created = client.get("/notifications", params={"event": "reservation.created"}).json()
    assert len(created) == 2
    page = client.get("/notifications", params={"limit": 1, "offset": 1}).json()
    assert [n["event"] for n in page] == ["reservation.cancelled"]


def test_same_event_is_saved_once():
    event = json.dumps({**CREATED, "event_id": str(uuid.uuid4())})
    assert handle_event(event) is not None
    assert handle_event(event) is None
    assert len(list_notifications()) == 1


def test_reason_of_a_cancellation_is_explained():
    data = {**CREATED, "event": "reservation.cancelled", "reason": "parking_deleted"}
    assert "le parking a été supprimé" in handle_event(json.dumps(data)).message


def test_values_refused_by_the_database_are_ignored():
    """Réessayer bloquerait tous les événements suivants."""
    assert handle_event(json.dumps({**CREATED, "user_id": 10**12})) is None
    assert handle_event(json.dumps({**CREATED, "event_id": "abc"})) is None


def test_events_are_saved_together():
    twice = {**CREATED, "event_id": str(uuid.uuid4()), "reservation_id": 2}
    refused = {**CREATED, "user_id": 10**12}
    raws = [json.dumps(data) for data in (CREATED, twice, twice)]
    assert [n.data["reservation_id"] for n in handle_events(raws)] == [1, 2]
    # Un message invalide ou refusé par la base n'empêche pas les autres d'être enregistrés
    raws = ["pas du json", json.dumps(refused), json.dumps(twice), json.dumps({**CREATED, "reservation_id": 3})]
    assert [n.data["reservation_id"] for n in handle_events(raws)] == [3]
    assert len(list_notifications()) == 3
    assert handle_events([]) == handle_events(["pas du json"]) == []


def test_old_table_is_upgraded_without_losing_data():
    n = handle_event(json.dumps(CREATED))
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE notifications DROP COLUMN event_id"))
    create_tables()
    create_tables()  # sans effet la deuxième fois
    assert client.get(f"/notifications/{n.id}").json() == n.model_dump()
    event = json.dumps({**CREATED, "event_id": str(uuid.uuid4())})
    assert handle_event(event) and not handle_event(event)


# --- Lecture du stream (avec un vrai Redis)


class Listeners:
    """Démarre un ou plusieurs listeners, comme autant de pods."""

    def __init__(self, redis_server):
        self.redis = redis_server
        self.stop = threading.Event()
        self.threads = []

    def publish(self, *payloads):
        for payload in payloads:
            self.redis().xadd(config.EVENT_SOURCE_STREAM, {"payload": payload})

    def start(self, handler=handle_events, factory=None):
        args = (self.stop, handler, factory or self.redis)
        thread = threading.Thread(target=consume_forever, args=args, daemon=True)
        thread.start()
        self.threads.append(thread)
        return thread

    def remaining(self):
        return self.redis().xlen(config.EVENT_SOURCE_STREAM)


@pytest.fixture
def listeners(redis_server):
    listeners = Listeners(redis_server)
    yield listeners
    listeners.stop.set()
    for thread in listeners.threads:
        thread.join(timeout=3)


def test_events_published_while_stopped_are_received(listeners):
    listeners.publish(json.dumps(CREATED))
    listeners.start()
    assert wait_for(lambda: len(list_notifications()) == 1)
    listeners.publish(json.dumps(CREATED), "pas du json")
    assert wait_for(lambda: len(list_notifications()) == 2)
    assert wait_for(lambda: listeners.remaining() == 0)  # traités puis supprimés du stream


def test_two_pods_share_the_events(listeners, monkeypatch):
    names = iter(["pod-1", "pod-2"])
    monkeypatch.setattr(listener.socket, "gethostname", lambda: next(names))
    listeners.start()
    listeners.start()
    listeners.publish(*(json.dumps({**CREATED, "reservation_id": i}) for i in range(30)))
    assert wait_for(lambda: listeners.remaining() == 0)
    ids = [n.data["reservation_id"] for n in list_notifications()]
    assert sorted(ids) == list(range(30))  # aucun perdu, aucun en double


def test_events_of_a_stopped_pod_are_taken_over(listeners, monkeypatch):
    monkeypatch.setattr(config, "CLAIM_IDLE_MS", 0)
    listeners.publish(json.dumps(CREATED))
    stream, group = config.EVENT_SOURCE_STREAM, config.CONSUMER_GROUP
    listeners.redis().xgroup_create(stream, group, id="0")
    # Le pod reçoit l'événement, puis s'arrête avant de le confirmer
    assert listeners.redis().xreadgroup(group, "pod-arrete", {stream: ">"})
    listeners.start()
    assert wait_for(lambda: len(list_notifications()) == 1)


def test_listener_survives_redis_outage(listeners):
    """Si Redis est injoignable, le listener réessaie au lieu de s'arrêter."""
    attempts = []

    def failing_factory():
        attempts.append(1)
        raise redis.ConnectionError("down")

    thread = listeners.start(factory=failing_factory)
    assert wait_for(lambda: len(attempts) >= 3), "pas de nouvelle tentative"
    assert thread.is_alive()


def test_event_is_retried_until_the_database_is_back(listeners):
    calls = []

    def flaky(raws):
        calls.append(raws)
        if len(calls) == 1:
            raise OperationalError("INSERT", {}, Exception("base arrêtée"))

    listeners.publish("1", "2")
    listeners.start(handler=flaky)
    assert wait_for(lambda: calls == [["1", "2"], ["1", "2"]]), calls


def test_ready_depends_on_the_database(monkeypatch):
    assert client.get("/ready").status_code == 200

    def down():
        raise OperationalError("SELECT 1", {}, Exception("base arrêtée"))

    monkeypatch.setattr(health, "ping", down)
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200  # le pod n'est pas redémarré
