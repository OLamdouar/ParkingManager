import json
import threading
import time

import fakeredis
import redis
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from src import config
from src.main import app
from src.services import listener
from src.services.listener import listen_forever
from src.services.notifications import handle_event, list_notifications

client = TestClient(app)  # sans "with" : le listener Redis n'est pas démarré dans les tests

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
    n = handle_event("reservation.created", json.dumps(CREATED))
    assert n is not None
    assert "confirmée" in n.message
    assert "Centre" in n.message and "AB-123-CD" in n.message
    assert client.get("/notifications").json()[0]["user_id"] == 1


def test_cancelled_event_message():
    data = {**CREATED, "event": "reservation.cancelled"}
    n = handle_event("reservation.cancelled", json.dumps(data))
    assert "annulée" in n.message


def test_invalid_json_is_ignored():
    assert handle_event("reservation.created", "pas du json") is None
    assert handle_event("reservation.created", "[1, 2]") is None
    assert handle_event("reservation.created", '{"user_id": "abc"}') is None
    assert list_notifications() == []


def test_filter_by_user():
    handle_event("reservation.created", json.dumps(CREATED))
    handle_event("reservation.created", json.dumps({**CREATED, "user_id": 2}))
    assert len(client.get("/notifications").json()) == 2
    only_2 = client.get("/notifications", params={"user_id": 2}).json()
    assert len(only_2) == 1 and only_2[0]["user_id"] == 2


def wait_for(condition, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_listener_receives_events_published_on_redis():
    server = fakeredis.FakeServer()
    factory = lambda: fakeredis.FakeRedis(server=server, decode_responses=True)
    stop = threading.Event()
    thread = threading.Thread(target=listen_forever, args=(stop, factory), daemon=True)
    thread.start()
    publisher = factory()
    try:
        assert wait_for(lambda: publisher.pubsub_numpat() == 1), "le listener ne s'est pas abonné"
        publisher.publish("reservation.created", json.dumps(CREATED))
        assert wait_for(lambda: len(list_notifications()) == 1), "notification non reçue"
        assert list_notifications()[0].event == "reservation.created"
    finally:
        stop.set()
        thread.join(timeout=3)


def test_listener_survives_redis_outage(monkeypatch):
    """Si Redis est injoignable, le listener réessaie au lieu de s'arrêter."""
    monkeypatch.setattr(config, "RECONNECT_DELAY", 0.05)
    attempts = []

    def failing_factory():
        attempts.append(1)
        raise redis.ConnectionError("down")

    stop = threading.Event()
    thread = threading.Thread(target=listen_forever, args=(stop, failing_factory), daemon=True)
    thread.start()
    try:
        assert wait_for(lambda: len(attempts) >= 3), "pas de nouvelle tentative"
        assert thread.is_alive()
    finally:
        stop.set()
        thread.join(timeout=3)


def test_get_notification():
    n = handle_event("reservation.created", json.dumps(CREATED))
    assert client.get(f"/notifications/{n.id}").json() == n.model_dump()
    assert client.get("/notifications/999999").status_code == 404


def test_filter_by_event_and_pagination():
    for event in ("reservation.created", "reservation.cancelled", "reservation.created"):
        handle_event(event, json.dumps({**CREATED, "event": event}))
    created = client.get("/notifications", params={"event": "reservation.created"}).json()
    assert len(created) == 2
    page = client.get("/notifications", params={"limit": 1, "offset": 1}).json()
    assert [n["event"] for n in page] == ["reservation.cancelled"]


def test_listener_survives_database_errors(monkeypatch):
    """Un événement non enregistré ne doit pas arrêter l'écoute."""
    calls = []

    def flaky(channel, raw):
        calls.append(raw)
        if len(calls) == 1:
            raise OperationalError("INSERT", {}, Exception("base arrêtée"))

    monkeypatch.setattr(listener, "handle_event", flaky)
    server = fakeredis.FakeServer()
    factory = lambda: fakeredis.FakeRedis(server=server, decode_responses=True)
    stop = threading.Event()
    thread = threading.Thread(target=listen_forever, args=(stop, factory), daemon=True)
    thread.start()
    try:
        assert wait_for(lambda: factory().pubsub_numpat() == 1)
        factory().publish("reservation.created", "1")
        factory().publish("reservation.created", "2")
        assert wait_for(lambda: calls == ["1", "2"])
    finally:
        stop.set()
        thread.join(timeout=3)
