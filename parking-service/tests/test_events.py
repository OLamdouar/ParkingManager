"""Événements publiés par ce service, et réaction à ceux du service Utilisateurs."""
import json
import threading
import time

import fakeredis
import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from src import config
from src.clients import event_bus, user_client
from src.clients.event_consumer import consume_forever
from src.main import app
from src.services import outbox, user_events
from tests.login import as_user

client = TestClient(app, headers=as_user(1, admin=True))  # sans "with" : les threads d'arrière-plan ne sont pas démarrés

VEHICLES = [
    {"id": 1, "user_id": 1, "plate": "AB-123-CD", "vehicle_type": "car"},
    {"id": 2, "user_id": 1, "plate": "EF-456-GH", "vehicle_type": "car"},
]


@pytest.fixture(autouse=True)
def fake_user_service(monkeypatch):
    monkeypatch.setattr(user_client, "fetch_user_vehicles", lambda user_id: VEHICLES)


@pytest.fixture
def fake_redis(monkeypatch):
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    monkeypatch.setattr(event_bus, "get_redis", lambda: fake)
    return fake


def in_stream(fake):
    return [json.loads(f["payload"]) for _, f in fake.xrange(config.EVENT_STREAM)]


def make_parking(name="Centre"):
    return client.post(
        "/parkings", json={"name": name, "address": "1 rue A", "car_spots": 3}
    ).json()["id"]


def reserve(pid, vehicle_id=1):
    return client.post(
        f"/parkings/{pid}/reservations", json={"vehicle_id": vehicle_id}
    )


def free_spots(pid):
    return client.get(f"/parkings/{pid}/availability").json()["availability"]["car"]["free"]


# --- Événements enregistrés avec la réservation


def test_reservation_saves_created_event(saved_events):
    r = reserve(make_parking())
    assert r.status_code == 201
    [event] = saved_events()
    assert event["event"] == "reservation.created"
    assert event["reservation_id"] == r.json()["id"]
    assert event["parking_name"] == "Centre"
    assert event["plate"] == "AB-123-CD"
    assert event["user_id"] == 1
    assert event["event_id"] and event["timestamp"]


def test_cancel_saves_cancelled_event(saved_events):
    rid = reserve(make_parking()).json()["id"]
    assert client.delete(f"/reservations/{rid}").status_code == 204
    created, cancelled = saved_events()
    assert cancelled["event"] == "reservation.cancelled"
    assert cancelled["reservation_id"] == rid
    assert cancelled["event_id"] != created["event_id"]


def test_failed_reservation_saves_nothing(saved_events):
    pid = make_parking()
    reserve(pid)
    assert reserve(pid).status_code == 409  # même véhicule deux fois
    assert len(saved_events()) == 1


def test_deleting_a_parking_announces_each_cancelled_reservation(saved_events):
    pid, other = make_parking(), make_parking("Gare")
    reserve(pid, vehicle_id=1)
    reserve(other, vehicle_id=2)
    assert client.delete(f"/parkings/{pid}").status_code == 204
    event = saved_events()[-1]
    assert len(saved_events()) == 3
    assert (event["event"], event["reason"]) == ("reservation.cancelled", "parking_deleted")
    assert (event["parking_name"], event["vehicle_id"]) == ("Centre", 1)


# --- Envoi à Redis


def test_events_are_sent_in_order_then_removed_from_the_outbox(fake_redis, saved_events):
    rid = reserve(make_parking()).json()["id"]
    client.delete(f"/reservations/{rid}")
    expected = saved_events()
    assert outbox.publish_pending() == 2
    assert in_stream(fake_redis) == expected
    assert saved_events() == []
    assert outbox.publish_pending() == 0


def test_event_waits_while_redis_is_down(monkeypatch, fake_redis, saved_events):
    """Redis arrêté : la réservation réussit, et l'événement part au retour de Redis."""
    monkeypatch.setattr(config, "OUTBOX_RETRY_DELAY", 0.05)
    attempts = []

    def broken_then_back():
        attempts.append(1)
        if len(attempts) < 3:
            raise redis.ConnectionError("connection refused")
        return fake_redis

    monkeypatch.setattr(event_bus, "get_redis", broken_then_back)
    assert reserve(make_parking()).status_code == 201
    stop = threading.Event()
    thread = threading.Thread(target=outbox.publish_forever, args=(stop,), daemon=True)
    thread.start()
    try:
        assert wait_for(lambda: len(in_stream(fake_redis)) == 1)
        assert wait_for(lambda: saved_events() == [])
        assert len(attempts) >= 3
    finally:
        stop.set()
        thread.join(timeout=3)


def test_only_one_pod_sends_at_a_time(fake_redis, saved_events):
    from sqlalchemy import text

    from src.db import Session

    reserve(make_parking())
    with Session.begin() as other_pod:
        other_pod.execute(text("SELECT pg_advisory_xact_lock(2)"))
        assert outbox.publish_pending() == 0
    assert outbox.publish_pending() == 1


# --- Suppressions annoncées par le service Utilisateurs


def test_deleted_vehicle_cancels_its_reservation(saved_events):
    pid = make_parking()
    reserve(pid, vehicle_id=1)
    reserve(pid, vehicle_id=2)
    user_events.handle_event('{"event": "vehicle.deleted", "vehicle_id": 1}')
    assert [r["vehicle_id"] for r in client.get("/reservations").json()] == [2]
    assert free_spots(pid) == 2
    event = saved_events()[-1]
    assert (event["event"], event["reason"]) == ("reservation.cancelled", "vehicle_deleted")


def test_deleted_user_cancels_all_their_reservations_once(saved_events):
    first, second = make_parking(), make_parking()
    reserve(first, vehicle_id=1)
    reserve(second, vehicle_id=2)
    for _ in range(2):  # le même événement peut arriver deux fois
        user_events.handle_event('{"event": "user.deleted", "user_id": 1}')
    assert client.get("/reservations").json() == []
    assert (free_spots(first), free_spots(second)) == (3, 3)
    assert [e.get("reason") for e in saved_events()] == [None, None, "user_deleted", "user_deleted"]


@pytest.mark.parametrize(
    "raw", ["pas du json", "[1]", "{}", '{"event": "autre"}', '{"event": "user.deleted"}',
            '{"event": "user.deleted", "user_id": "1"}'],
)
def test_invalid_user_events_are_ignored(raw):
    user_events.handle_event(raw)


# --- Lecture du stream (avec un vrai Redis)


def wait_for(condition, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_event_is_retried_until_the_database_is_back(redis_server):
    # Publié avant même que le groupe existe
    redis_server().xadd(config.EVENT_SOURCE_STREAM, {"payload": "1"})
    redis_server().xadd(config.EVENT_SOURCE_STREAM, {"payload": "2"})
    calls = []

    def flaky(raw):
        calls.append(raw)
        if len(calls) == 1:
            raise OperationalError("SELECT", {}, Exception("base arrêtée"))

    stop = threading.Event()
    thread = threading.Thread(target=consume_forever, args=(stop, flaky, redis_server), daemon=True)
    thread.start()
    try:
        assert wait_for(lambda: calls == ["1", "1", "2"]), calls
        assert wait_for(lambda: redis_server().xlen(config.EVENT_SOURCE_STREAM) == 0)
    finally:
        stop.set()
        thread.join(timeout=3)
