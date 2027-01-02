"""Protection contre les robots : personne ne prend toutes les places avec un script."""
from concurrent.futures import ThreadPoolExecutor

import fakeredis
import pytest
import redis

from src import config, rate_limit
from src.clients import user_client

from tests.test_reservations import client, make_parking, reserve


@pytest.fixture(autouse=True)
def protections(monkeypatch):
    monkeypatch.setattr(rate_limit, "client", fakeredis.FakeRedis(server=fakeredis.FakeServer()))
    monkeypatch.setattr(config, "RATE_LIMITS", True)
    monkeypatch.setattr(
        user_client,
        "fetch_user_vehicles",
        # Chaque personne a 50 voitures : 100 à 149 pour la première, 200 à 249 pour la deuxième...
        lambda user_id: [
            {"id": user_id * 100 + i, "user_id": user_id, "plate": f"P-{user_id}-{i}", "vehicle_type": "car"}
            for i in range(50)
        ],
    )


def test_too_many_requests_from_one_account(monkeypatch):
    monkeypatch.setattr(config, "RESERVATION_LIMIT", (2, 600))
    pid = make_parking(car_spots=10)
    answers = [reserve(pid, 1, 100 + i) for i in range(3)]
    assert [r.status_code for r in answers] == [201, 201, 429]
    assert int(answers[-1].headers["Retry-After"]) > 0
    assert reserve(pid, 2, 200).status_code == 201  # les autres ne sont pas bloqués


def test_one_account_cannot_take_every_spot(monkeypatch):
    monkeypatch.setattr(config, "MAX_ACTIVE_RESERVATIONS", 3)
    first, second = make_parking(car_spots=10), make_parking(car_spots=10)
    # Des demandes simultanées, sur deux parkings, ne dépassent pas la limite
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda i: reserve([first, second][i % 2], 1, 100 + i), range(8)))
    codes = [r.status_code for r in answers]
    assert (codes.count(201), codes.count(409)) == (3, 5)
    assert reserve(first, 2, 200).status_code == 201
    # Annuler une réservation permet d'en faire une autre
    done = next(r.json() for r in answers if r.status_code == 201)
    client.delete(f"/reservations/{done['id']}")
    assert reserve(first, 1, 120).status_code == 201


def test_works_without_redis(monkeypatch):
    class Broken:
        def __getattr__(self, name):
            raise redis.ConnectionError("arrêté")

    monkeypatch.setattr(rate_limit, "client", Broken())
    assert reserve(make_parking(), 1, 100).status_code == 201
