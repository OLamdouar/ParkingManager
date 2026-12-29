from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from src.main import app
from src.routes import health
from tests.login import as_user

client = TestClient(app, headers=as_user(1000, admin=True))


def make_user(name="Omar", email="omar@example.com"):
    return client.post(
        "/auth/register", json={"name": name, "email": email, "password": "mot-de-passe-test"}
    )


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_create_and_get_user():
    r = make_user(email="  Omar@Example.com ")
    assert r.status_code == 201
    assert r.json()["email"] == "omar@example.com"
    uid = r.json()["id"]
    assert client.get(f"/users/{uid}").json()["name"] == "Omar"


def test_duplicate_email_returns_409():
    make_user()
    assert make_user().status_code == 409


def test_invalid_email_returns_422():
    assert make_user(email="pas-un-email").status_code == 422


def test_unknown_user_returns_404():
    assert client.get("/users/999").status_code == 404


def test_add_and_list_vehicles():
    uid = make_user().json()["id"]
    r = client.post(
        f"/users/{uid}/vehicles", json={"plate": "ab-123-cd", "vehicle_type": "car"}
    )
    assert r.status_code == 201
    assert r.json()["plate"] == "AB-123-CD"
    client.post(f"/users/{uid}/vehicles", json={"plate": "MOTO-1", "vehicle_type": "motorcycle"})
    listed = client.get(f"/users/{uid}/vehicles").json()
    assert len(listed) == 2


def test_duplicate_plate_returns_409():
    uid = make_user().json()["id"]
    body = {"plate": "AB-123-CD", "vehicle_type": "car"}
    client.post(f"/users/{uid}/vehicles", json=body)
    assert client.post(f"/users/{uid}/vehicles", json=body).status_code == 409


def test_vehicle_for_unknown_user_returns_404():
    r = client.post("/users/999/vehicles", json={"plate": "AB-123-CD", "vehicle_type": "car"})
    assert r.status_code == 404


def test_delete_user_removes_vehicles():
    uid = make_user().json()["id"]
    vid = client.post(
        f"/users/{uid}/vehicles", json={"plate": "AB-123-CD", "vehicle_type": "car"}
    ).json()["id"]
    assert client.delete(f"/users/{uid}").status_code == 204
    assert client.get(f"/vehicles/{vid}").status_code == 404


def test_delete_vehicle():
    uid = make_user().json()["id"]
    vid = client.post(
        f"/users/{uid}/vehicles", json={"plate": "AB-123-CD", "vehicle_type": "car"}
    ).json()["id"]
    assert client.delete(f"/vehicles/{vid}").status_code == 204
    assert client.delete(f"/vehicles/{vid}").status_code == 404


def test_update_user_changes_only_given_fields():
    uid = make_user().json()["id"]
    r = client.patch(f"/users/{uid}", json={"name": "Omar L."})
    assert r.status_code == 200
    assert r.json() == {
        "id": uid,
        "name": "Omar L.",
        "email": "omar@example.com",
        "is_admin": False,
    }
    assert client.get(f"/users/{uid}").json()["name"] == "Omar L."


def test_update_user_validation_and_conflicts():
    uid = make_user().json()["id"]
    make_user(name="Lina", email="lina@example.com")
    assert client.patch(f"/users/{uid}", json={"email": "LINA@example.com"}).status_code == 409
    assert client.patch(f"/users/{uid}", json={"email": "omar@example.com"}).status_code == 200
    assert client.patch(f"/users/{uid}", json={"email": "invalide"}).status_code == 422
    assert client.patch(f"/users/{uid}", json={"name": None}).status_code == 422
    assert client.patch("/users/999", json={"name": "X"}).status_code == 404


def test_get_vehicle():
    uid = make_user().json()["id"]
    vehicle = client.post(
        f"/users/{uid}/vehicles", json={"plate": "AB-123-CD", "vehicle_type": "car"}
    ).json()
    assert client.get(f"/vehicles/{vehicle['id']}").json() == vehicle
    assert client.get("/vehicles/999").status_code == 404


def test_list_users_pagination():
    ids = [make_user(email=f"u{i}@example.com").json()["id"] for i in range(4)]
    page = client.get("/users", params={"limit": 2, "offset": 1}).json()
    assert [u["id"] for u in page] == ids[1:3]
    assert len(client.get("/users").json()) == 4
    assert client.get("/users", params={"limit": 0}).status_code == 422


def test_id_too_large_for_the_database_returns_422():
    assert client.get("/users/99999999999999").status_code == 422


def test_ready_depends_on_the_database(monkeypatch):
    assert client.get("/ready").status_code == 200

    def down():
        raise OperationalError("SELECT 1", {}, Exception("base arrêtée"))

    monkeypatch.setattr(health, "ping", down)
    assert client.get("/ready").status_code == 503
    assert client.get("/health").status_code == 200  # le pod n'est pas redémarré
