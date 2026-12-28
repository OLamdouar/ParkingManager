import json

import fakeredis
import pytest
import redis
from fastapi.testclient import TestClient

from src.clients import event_bus, user_client
from src.main import app
from src.store import parkings, reservations, spots

client = TestClient(app)

# Vraie fonction, capturée avant que la fixture autouse (conftest.py) ne la remplace
REAL_PUBLISH_EVENT = event_bus.publish_event

VEHICLES = [{"id": 1, "user_id": 1, "plate": "AB-123-CD", "vehicle_type": "car"}]


def setup_function():
    parkings.clear()
    spots.clear()
    reservations.clear()


@pytest.fixture
def fake_user_service(monkeypatch):
    monkeypatch.setattr(user_client, "fetch_user_vehicles", lambda user_id: VEHICLES)


def make_parking():
    return client.post(
        "/parkings",
        json={"name": "Centre", "address": "1 rue A", "car_spots": 2, "motorcycle_spots": 0},
    ).json()["id"]


def reserve(pid):
    return client.post(f"/parkings/{pid}/reservations", json={"user_id": 1, "vehicle_id": 1})


def test_reservation_publishes_created_event(fake_user_service, published_events):
    pid = make_parking()
    r = reserve(pid)
    assert r.status_code == 201
    assert len(published_events) == 1
    event_type, data = published_events[0]
    assert event_type == "reservation.created"
    assert data["reservation_id"] == r.json()["id"]
    assert data["parking_name"] == "Centre"
    assert data["plate"] == "AB-123-CD"
    assert data["user_id"] == 1


def test_cancel_publishes_cancelled_event(fake_user_service, published_events):
    pid = make_parking()
    rid = reserve(pid).json()["id"]
    published_events.clear()
    assert client.delete(f"/reservations/{rid}").status_code == 204
    assert [e[0] for e in published_events] == ["reservation.cancelled"]
    assert published_events[0][1]["reservation_id"] == rid


def test_failed_reservation_publishes_nothing(fake_user_service, published_events):
    pid = make_parking()
    reserve(pid)
    published_events.clear()
    assert reserve(pid).status_code == 409  # même véhicule deux fois
    assert published_events == []


def test_publish_event_sends_json_on_the_event_channel(monkeypatch):
    """Vérifie la vraie fonction publish_event avec un Redis simulé."""
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    monkeypatch.setattr(event_bus, "get_redis", lambda: fake)
    monkeypatch.setattr(event_bus, "publish_event", REAL_PUBLISH_EVENT)

    pubsub = fake.pubsub(ignore_subscribe_messages=True)
    pubsub.subscribe("reservation.created")
    event_bus.publish_event("reservation.created", {"reservation_id": 7, "plate": "X"})
    message = None
    for _ in range(5):  # le 1er appel peut consommer la confirmation d'abonnement
        message = pubsub.get_message(timeout=1)
        if message:
            break
    payload = json.loads(message["data"])
    assert message["channel"] == "reservation.created"
    assert payload["event"] == "reservation.created"
    assert payload["reservation_id"] == 7
    assert "timestamp" in payload


def test_redis_down_does_not_break_reservation(monkeypatch):
    """Si Redis est arrêté, la réservation réussit quand même."""

    class BrokenRedis:
        def publish(self, *args, **kwargs):
            raise redis.ConnectionError("connection refused")

    monkeypatch.setattr(event_bus, "get_redis", lambda: BrokenRedis())
    monkeypatch.setattr(event_bus, "publish_event", REAL_PUBLISH_EVENT)
    monkeypatch.setattr(user_client, "fetch_user_vehicles", lambda user_id: VEHICLES)
    pid = make_parking()
    assert reserve(pid).status_code == 201
