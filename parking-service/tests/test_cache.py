"""Cache des lectures : il ne doit jamais servir une valeur périmée, ni être indispensable."""
import fakeredis
import pytest
import redis
from sqlalchemy import update

from src import config
from src.clients import cache
from src.db import Session
from src.models import ParkingRow, SpotRow
from src.services import parkings as service

from tests.test_reservations import client, fake_user_service, make_parking, reserve  # noqa: F401


@pytest.fixture(autouse=True)
def fake_cache(monkeypatch):
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer())
    monkeypatch.setattr(config, "CACHE_URL", "redis://test")
    monkeypatch.setattr(cache, "_client", fake)
    monkeypatch.setattr(cache, "_retry_at", 0.0)
    return fake


def free(pid):
    return client.get(f"/parkings/{pid}/availability").json()["availability"]["car"]["free"]


def spot_statuses(pid):
    return [s["status"] for s in client.get(f"/parkings/{pid}/spots").json()]


def change_behind_the_cache(statement):
    """Modifie la base sans prévenir le cache."""
    with Session.begin() as db:
        db.execute(statement)


def test_second_read_does_not_use_the_database():
    pid = make_parking()
    reads = [f"/parkings{path}" for path in ("", f"/{pid}", f"/{pid}/availability", f"/{pid}/spots")]
    first = [client.get(url).json() for url in reads]
    change_behind_the_cache(update(ParkingRow).values(name="Autre"))
    change_behind_the_cache(update(SpotRow).values(status="reserved"))
    assert [client.get(url).json() for url in reads] == first


def test_same_answer_with_and_without_cache(monkeypatch):
    pid = make_parking()
    urls = ["/parkings", f"/parkings/{pid}", f"/parkings/{pid}/availability"]
    urls += [f"/parkings/{pid}/spots", f"/parkings/{pid}/spots?vehicle_type=car&limit=1&offset=1"]
    answers = [[client.get(url) for url in urls] for _ in range(2)]  # lus dans la base, puis dans le cache
    monkeypatch.setattr(config, "CACHE_URL", "")
    answers.append([client.get(url) for url in urls])
    for from_db, from_cache, without in zip(*answers):
        assert from_db.json() == from_cache.json() == without.json()
        assert from_cache.headers["content-type"] == "application/json"


def test_every_change_is_visible_at_once(fake_user_service):  # noqa: F811
    pid = make_parking(car_spots=2)
    assert (free(pid), spot_statuses(pid)) == (2, ["free", "free", "free"])

    reservation = reserve(pid).json()
    assert (free(pid), spot_statuses(pid)) == (1, ["reserved", "free", "free"])

    client.delete(f"/reservations/{reservation['id']}")
    assert (free(pid), spot_statuses(pid)) == (2, ["free", "free", "free"])

    client.patch(f"/spots/{reservation['spot_id']}", json={"status": "occupied"})
    assert (free(pid), spot_statuses(pid)) == (1, ["occupied", "free", "free"])

    assert len(client.get("/parkings").json()) == 1
    client.patch(f"/parkings/{pid}", json={"name": "Nouveau"})
    assert client.get(f"/parkings/{pid}").json()["name"] == "Nouveau"
    assert client.get("/parkings").json()[0]["name"] == "Nouveau"

    make_parking()
    assert len(client.get("/parkings").json()) == 2

    client.delete(f"/parkings/{pid}")
    assert len(client.get("/parkings").json()) == 1
    assert client.get(f"/parkings/{pid}").status_code == 404
    assert client.get(f"/parkings/{pid}/availability").status_code == 404


def test_value_read_before_a_change_and_stored_after_is_ignored(fake_user_service, monkeypatch):  # noqa: F811
    pid = make_parking(car_spots=2)
    read = service.get_availability

    def slow_read(parking_id):
        old = read(parking_id)
        reserve(pid)  # une réservation aboutit entre la lecture et le rangement dans le cache
        return old

    monkeypatch.setattr(service, "get_availability", slow_read)
    assert free(pid) == 2
    monkeypatch.setattr(service, "get_availability", read)
    assert free(pid) == 1


def test_reservation_always_checks_the_database(fake_user_service):  # noqa: F811
    pid = make_parking(car_spots=1)
    assert free(pid) == 1
    change_behind_the_cache(update(SpotRow).values(status="occupied"))
    assert free(pid) == 1  # le cache se trompe...
    assert reserve(pid).status_code == 409  # ... mais pas la réservation


def test_works_without_the_cache(fake_user_service, monkeypatch):  # noqa: F811
    calls = []

    class Broken:
        def __getattr__(self, name):
            calls.append(name)
            raise redis.ConnectionError("arrêté")

    pid = make_parking(car_spots=2)
    monkeypatch.setattr(cache, "_client", Broken())
    assert free(pid) == 2
    assert reserve(pid).status_code == 201
    assert free(pid) == 1
    assert len(calls) == 1  # après une panne, on n'attend pas le cache à chaque requête
