from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from src.main import app
from src.routes import health
from tests.login import as_user

client = TestClient(app, headers=as_user(1, admin=True))


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_create_parking_generates_spots():
    r = client.post(
        "/parkings",
        json={"name": "Centre", "address": "1 rue A", "car_spots": 3, "motorcycle_spots": 2},
    )
    assert r.status_code == 201
    pid = r.json()["id"]
    all_spots = client.get(f"/parkings/{pid}/spots").json()
    assert len(all_spots) == 5
    motos = client.get(f"/parkings/{pid}/spots", params={"vehicle_type": "motorcycle"}).json()
    assert len(motos) == 2


def test_availability_updates_after_status_change():
    pid = client.post(
        "/parkings",
        json={"name": "Gare", "address": "2 rue B", "car_spots": 2, "motorcycle_spots": 1},
    ).json()["id"]
    spot_id = client.get(f"/parkings/{pid}/spots", params={"vehicle_type": "car"}).json()[0]["id"]
    r = client.patch(f"/spots/{spot_id}", json={"status": "occupied"})
    assert r.status_code == 200
    avail = client.get(f"/parkings/{pid}/availability").json()["availability"]
    assert avail["car"] == {"total": 2, "free": 1}
    assert avail["motorcycle"] == {"total": 1, "free": 1}


def test_unknown_parking_returns_404():
    assert client.get("/parkings/999").status_code == 404


def test_delete_parking_removes_spots():
    pid = client.post(
        "/parkings", json={"name": "X", "address": "Y", "car_spots": 2}
    ).json()["id"]
    spot_id = client.get(f"/parkings/{pid}/spots").json()[0]["id"]
    assert client.delete(f"/parkings/{pid}").status_code == 204
    assert client.get(f"/parkings/{pid}").status_code == 404
    assert client.get(f"/spots/{spot_id}").status_code == 404


def test_validation_rejects_negative_spots():
    r = client.post("/parkings", json={"name": "X", "address": "Y", "car_spots": -1})
    assert r.status_code == 422


def test_update_parking_changes_only_given_fields():
    parking = client.post(
        "/parkings", json={"name": "Centre", "address": "1 rue A", "car_spots": 2}
    ).json()
    r = client.patch(f"/parkings/{parking['id']}", json={"name": "Centre-ville"})
    assert r.status_code == 200
    assert r.json() == {**parking, "name": "Centre-ville"}
    assert client.patch(f"/parkings/{parking['id']}", json={"name": None}).status_code == 422
    assert client.patch("/parkings/999", json={"name": "X"}).status_code == 404


def test_get_spot():
    pid = client.post(
        "/parkings", json={"name": "X", "address": "Y", "car_spots": 1}
    ).json()["id"]
    spot = client.get(f"/parkings/{pid}/spots").json()[0]
    assert client.get(f"/spots/{spot['id']}").json() == spot
    assert client.get("/spots/999999").status_code == 404


def test_list_spots_pagination():
    pid = client.post(
        "/parkings", json={"name": "X", "address": "Y", "car_spots": 5}
    ).json()["id"]
    page = client.get(f"/parkings/{pid}/spots", params={"limit": 2, "offset": 1}).json()
    assert [s["number"] for s in page] == [2, 3]


def test_ready_depends_on_the_database(monkeypatch):
    assert client.get("/ready").status_code == 200

    def down():
        raise OperationalError("SELECT 1", {}, Exception("base arrêtée"))

    monkeypatch.setattr(health, "ping", down)
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200  # le pod n'est pas redémarré
