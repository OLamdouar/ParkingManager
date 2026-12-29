"""Suppressions annoncées au service Parkings (boîte d'envoi puis Redis)."""
import json

import fakeredis
import pytest
import redis
from fastapi.testclient import TestClient

from src import config
from src.clients import event_bus
from src.db import Session
from src.main import app
from src.models import OutboxRow
from src.services import outbox
from tests.login import as_user

client = TestClient(app, headers=as_user(1000, admin=True))  # sans "with" : le thread d'envoi n'est pas démarré


def saved_events():
    with Session() as db:
        return [row.payload for row in db.query(OutboxRow).order_by(OutboxRow.id)]


@pytest.fixture
def user_and_vehicle():
    account = {"name": "Omar", "email": "omar@example.com", "password": "mot-de-passe-test"}
    uid = client.post("/auth/register", json=account).json()["id"]
    vehicle = client.post(
        f"/users/{uid}/vehicles", json={"plate": "AB-123-CD", "vehicle_type": "car"}
    ).json()
    return uid, vehicle["id"]


def test_deletions_are_saved_as_events(user_and_vehicle):
    uid, vid = user_and_vehicle
    assert saved_events() == []
    client.delete(f"/vehicles/{vid}")
    client.delete(f"/users/{uid}")
    vehicle_deleted, user_deleted = saved_events()
    assert (vehicle_deleted["event"], vehicle_deleted["vehicle_id"]) == ("vehicle.deleted", vid)
    assert (user_deleted["event"], user_deleted["user_id"]) == ("user.deleted", uid)


def test_failed_deletion_saves_nothing():
    assert client.delete("/users/999").status_code == 404
    assert client.delete("/vehicles/999").status_code == 404
    assert saved_events() == []


def test_event_is_kept_until_redis_accepts_it(user_and_vehicle, monkeypatch):
    uid, _ = user_and_vehicle

    def down():
        raise redis.ConnectionError("connection refused")

    monkeypatch.setattr(event_bus, "get_redis", down)
    assert client.delete(f"/users/{uid}").status_code == 204
    with pytest.raises(redis.ConnectionError):
        outbox.publish_pending()
    assert len(saved_events()) == 1

    fake = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(event_bus, "get_redis", lambda: fake)
    assert outbox.publish_pending() == 1
    assert saved_events() == []
    [(_, fields)] = fake.xrange(config.EVENT_STREAM)
    assert json.loads(fields["payload"])["user_id"] == uid
