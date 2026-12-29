from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from src.clients import user_client
from src.errors import NotFoundError, ServiceError, UpstreamUnavailableError
from src.main import app
from src.schemas import ReservationIn
from src.services.reservations import create_reservation, list_reservations
from tests.login import as_user

client = TestClient(app, headers=as_user(1, admin=True))

# Faux service Utilisateurs : utilisateur 1 (voiture id 1, moto id 2), utilisateur 2 (voiture id 3)
VEHICLES = {
    1: [
        {"id": 1, "user_id": 1, "plate": "AB-123-CD", "vehicle_type": "car"},
        {"id": 2, "user_id": 1, "plate": "MOTO-1", "vehicle_type": "motorcycle"},
    ],
    2: [{"id": 3, "user_id": 2, "plate": "ZZ-999-ZZ", "vehicle_type": "car"}],
}


@pytest.fixture
def fake_user_service(monkeypatch):
    def fake(user_id):
        if user_id not in VEHICLES:
            raise NotFoundError("Utilisateur introuvable")
        return VEHICLES[user_id]

    monkeypatch.setattr(user_client, "fetch_user_vehicles", fake)


def make_parking(car_spots=2, motorcycle_spots=1):
    return client.post(
        "/parkings",
        json={
            "name": "Centre",
            "address": "1 rue A",
            "car_spots": car_spots,
            "motorcycle_spots": motorcycle_spots,
        },
    ).json()["id"]


def reserve(pid, user_id=1, vehicle_id=1):
    return client.post(
        f"/parkings/{pid}/reservations",
        json={"vehicle_id": vehicle_id},
        headers=as_user(user_id),
    )


def test_reserve_car_spot(fake_user_service):
    pid = make_parking()
    r = reserve(pid)
    assert r.status_code == 201
    body = r.json()
    assert body["vehicle_type"] == "car"
    assert body["plate"] == "AB-123-CD"
    avail = client.get(f"/parkings/{pid}/availability").json()["availability"]
    assert avail["car"] == {"total": 2, "free": 1}
    assert avail["motorcycle"] == {"total": 1, "free": 1}


def test_motorcycle_gets_motorcycle_spot(fake_user_service):
    pid = make_parking()
    r = reserve(pid, vehicle_id=2)
    assert r.status_code == 201
    assert r.json()["vehicle_type"] == "motorcycle"
    avail = client.get(f"/parkings/{pid}/availability").json()["availability"]
    assert avail["motorcycle"]["free"] == 0
    assert avail["car"]["free"] == 2


def test_no_free_spot_of_right_type_returns_409(fake_user_service):
    pid = make_parking(car_spots=2, motorcycle_spots=0)
    assert reserve(pid, vehicle_id=2).status_code == 409


def test_last_spot_cannot_be_reserved_twice(fake_user_service):
    pid = make_parking(car_spots=1, motorcycle_spots=0)
    assert reserve(pid, user_id=1, vehicle_id=1).status_code == 201
    assert reserve(pid, user_id=2, vehicle_id=3).status_code == 409


def test_same_vehicle_cannot_reserve_twice(fake_user_service):
    pid = make_parking()
    assert reserve(pid).status_code == 201
    assert reserve(pid).status_code == 409


def test_unknown_user_returns_404(fake_user_service):
    pid = make_parking()
    assert reserve(pid, user_id=999).status_code == 404


def test_vehicle_of_another_user_returns_404(fake_user_service):
    pid = make_parking()
    assert reserve(pid, user_id=1, vehicle_id=3).status_code == 404


def test_unknown_parking_returns_404(fake_user_service):
    assert reserve(999).status_code == 404


def test_cancel_reservation_frees_spot(fake_user_service):
    pid = make_parking(car_spots=1, motorcycle_spots=0)
    rid = reserve(pid).json()["id"]
    assert client.delete(f"/reservations/{rid}").status_code == 204
    avail = client.get(f"/parkings/{pid}/availability").json()["availability"]
    assert avail["car"]["free"] == 1
    assert client.delete(f"/reservations/{rid}").status_code == 404


def test_list_reservations_filtered_by_user(fake_user_service):
    pid = make_parking()
    reserve(pid, user_id=1, vehicle_id=1)
    reserve(pid, user_id=2, vehicle_id=3)
    assert len(list_reservations()) == 2
    only_user_2 = client.get("/reservations", headers=as_user(2)).json()
    assert len(only_user_2) == 1 and only_user_2[0]["plate"] == "ZZ-999-ZZ"


def test_delete_parking_removes_its_reservations(fake_user_service):
    pid = make_parking()
    reserve(pid)
    assert client.delete(f"/parkings/{pid}").status_code == 204
    assert list_reservations() == []


def test_concurrent_reservations_never_share_a_spot(monkeypatch):
    """20 utilisateurs réservent en même temps dans un parking de 5 places."""
    monkeypatch.setattr(
        user_client,
        "fetch_user_vehicles",
        lambda user_id: [
            {"id": user_id, "user_id": user_id, "plate": f"P{user_id}", "vehicle_type": "car"}
        ],
    )
    pid = make_parking(car_spots=5, motorcycle_spots=0)

    def attempt(user_id):
        try:
            return create_reservation(pid, ReservationIn(user_id=user_id, vehicle_id=user_id))
        except ServiceError as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(1, 21)))

    successes = [r for r in results if not isinstance(r, int)]
    assert len(successes) == 5
    assert results.count(409) == 15
    assert len({r.spot_id for r in successes}) == 5


def test_get_reservation(fake_user_service):
    pid = make_parking()
    reservation = reserve(pid).json()
    assert client.get(f"/reservations/{reservation['id']}").json() == reservation
    assert client.get("/reservations/999999").status_code == 404


def test_list_reservations_of_a_parking(fake_user_service):
    first, second = make_parking(), make_parking()
    reserve(first, user_id=1, vehicle_id=1)
    reserve(second, user_id=2, vehicle_id=3)
    listed = client.get(f"/parkings/{first}/reservations").json()
    assert [r["vehicle_id"] for r in listed] == [1]
    assert client.get("/parkings/999999/reservations").status_code == 404


def test_reserved_spot_cannot_be_freed_without_cancelling(fake_user_service):
    pid = make_parking(car_spots=1, motorcycle_spots=0)
    reservation = reserve(pid).json()
    spot_url = f"/spots/{reservation['spot_id']}"
    assert client.patch(spot_url, json={"status": "free"}).status_code == 409
    assert client.patch(spot_url, json={"status": "occupied"}).status_code == 200
    assert reserve(pid, user_id=2, vehicle_id=3).status_code == 409
    client.delete(f"/reservations/{reservation['id']}")
    assert client.get(spot_url).json()["status"] == "free"


def test_concurrent_reservations_of_the_same_vehicle(fake_user_service):
    """Un même véhicule envoyé 10 fois en même temps n'obtient qu'une place."""
    pid = make_parking(car_spots=10, motorcycle_spots=0)
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = [r.status_code for r in pool.map(lambda _: reserve(pid), range(10))]
    assert sorted(codes) == [201] + [409] * 9
    avail = client.get(f"/parkings/{pid}/availability").json()["availability"]
    assert avail["car"] == {"total": 10, "free": 9}


def test_concurrent_cancellations_and_deletion_do_not_deadlock(monkeypatch):
    """Annulations, changements de statut et suppression du parking en même temps."""
    monkeypatch.setattr(
        user_client,
        "fetch_user_vehicles",
        lambda user_id: [
            {"id": user_id, "user_id": user_id, "plate": f"P{user_id}", "vehicle_type": "car"}
        ],
    )
    pid = make_parking(car_spots=20, motorcycle_spots=0)
    booked = [reserve(pid, user_id=i, vehicle_id=i).json() for i in range(1, 11)]

    actions = [lambda: client.delete(f"/parkings/{pid}")]
    for r in booked:
        actions.append(lambda r=r: client.delete(f"/reservations/{r['id']}"))
        actions.append(lambda r=r: client.patch(f"/spots/{r['spot_id']}", json={"status": "free"}))
        actions.append(lambda r=r: reserve(pid, r["user_id"] + 100, r["vehicle_id"] + 100))
    with ThreadPoolExecutor(max_workers=16) as pool:
        codes = {r.status_code for r in pool.map(lambda action: action(), actions)}
    assert codes <= {200, 201, 204, 404, 409}
    assert list_reservations() == []


# --- Demande répétée avec la même clé


def reserve_with_key(pid, key, user_id=1, vehicle_id=1):
    return client.post(
        f"/parkings/{pid}/reservations",
        json={"vehicle_id": vehicle_id},
        headers={**as_user(user_id), "Idempotency-Key": key},
    )


def test_same_key_returns_the_first_reservation(fake_user_service, saved_events):
    pid = make_parking()
    first = reserve_with_key(pid, "cle-numero-1")
    again = reserve_with_key(pid, "cle-numero-1")
    assert (first.status_code, again.status_code) == (201, 201)
    assert again.json() == first.json()
    assert len(list_reservations()) == 1
    assert len(saved_events()) == 1
    # Une nouvelle demande, avec une autre clé, est bien refusée
    assert reserve_with_key(pid, "cle-numero-2").status_code == 409


def test_same_key_works_while_user_service_is_down(fake_user_service, monkeypatch):
    pid = make_parking()
    first = reserve_with_key(pid, "cle-numero-1").json()

    def down(user_id):
        raise UpstreamUnavailableError("Service Utilisateurs indisponible")

    monkeypatch.setattr(user_client, "fetch_user_vehicles", down)
    assert reserve_with_key(pid, "cle-numero-1").json() == first
    assert reserve_with_key(pid, "cle-numero-2").status_code == 503


def test_key_cannot_be_reused_for_another_request(fake_user_service):
    pid = make_parking()
    reserve_with_key(pid, "cle-numero-1")
    r = reserve_with_key(pid, "cle-numero-1", user_id=2, vehicle_id=3)
    assert r.status_code == 409
    assert reserve_with_key(pid, "court").status_code == 422


def test_failed_request_can_be_retried_with_the_same_key(fake_user_service):
    pid = make_parking(car_spots=1, motorcycle_spots=0)
    blocking = reserve(pid, user_id=2, vehicle_id=3).json()["id"]
    assert reserve_with_key(pid, "cle-numero-1").status_code == 409
    client.delete(f"/reservations/{blocking}")
    assert reserve_with_key(pid, "cle-numero-1").status_code == 201


def test_simultaneous_requests_with_the_same_key(fake_user_service):
    pid = make_parking(car_spots=10, motorcycle_spots=0)
    with ThreadPoolExecutor(max_workers=10) as pool:
        replies = list(pool.map(lambda _: reserve_with_key(pid, "cle-numero-1"), range(10)))
    assert {r.status_code for r in replies} == {201}
    assert len({r.json()["id"] for r in replies}) == 1
    avail = client.get(f"/parkings/{pid}/availability").json()["availability"]
    assert avail["car"]["free"] == 9
