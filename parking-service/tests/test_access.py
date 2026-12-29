"""Qui a le droit de faire quoi."""
import base64
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from src.clients import user_client
from src.main import app
from tests.login import KEY, as_user, token

client = TestClient(app)
admin = TestClient(app, headers=as_user(100, admin=True))


@pytest.fixture(autouse=True)
def fake_user_service(monkeypatch):
    """Chaque utilisateur a une voiture qui porte son numéro."""
    monkeypatch.setattr(
        user_client,
        "fetch_user_vehicles",
        lambda uid: [{"id": uid, "user_id": uid, "plate": f"P-{uid}", "vehicle_type": "car"}],
    )


def make_parking():
    return admin.post("/parkings", json={"name": "Centre", "address": "1 rue A", "car_spots": 3}).json()["id"]


def reserve(pid, user_id):
    return client.post(
        f"/parkings/{pid}/reservations", json={"vehicle_id": user_id}, headers=as_user(user_id)
    )


def unsigned() -> str:
    parts = ({"alg": "none", "typ": "JWT"}, {"iss": "user-service", "sub": "1", "exp": time.time() + 60})
    return ".".join(base64.urlsafe_b64encode(json.dumps(p).encode()).decode().rstrip("=") for p in parts) + "."


def with_other_content() -> str:
    """Contenu remplacé par celui d'un administrateur, en gardant la signature d'un vrai jeton."""
    head, _, signature = token(1).split(".")
    return ".".join([head, token(1, admin=True).split(".")[1], signature])


@pytest.mark.parametrize(
    "bad",
    [
        "n'importe quoi",
        unsigned(),
        with_other_content(),
        token(1, key=Ed25519PrivateKey.generate()),
        token(1, key="x" * 32, algorithm="HS256"),
        token(1, exp=time.time() - 1),
        token(1, iss="quelqu'un d'autre"),
    ],
    ids=["illisible", "sans signature", "modifié", "autre clé", "autre algorithme", "expiré", "autre émetteur"],
)
def test_bad_tokens_are_refused(bad):
    r = client.get("/reservations", headers={"Cookie": f"access_token={bad}"})
    assert (r.status_code, r.json()["detail"]) == (401, "Session expirée")
    assert client.get("/reservations", headers={"Cookie": f"access_token={token(1, key=KEY)}"}).status_code != 401


def test_everyone_can_look_at_parkings():
    pid = make_parking()
    for url in ("/parkings", f"/parkings/{pid}", f"/parkings/{pid}/spots", f"/parkings/{pid}/availability"):
        assert client.get(url).status_code == 200


def test_only_admins_manage_parkings():
    pid = make_parking()
    spot = client.get(f"/parkings/{pid}/spots").json()[0]["id"]
    actions = [
        ("POST", "/parkings", {"name": "X", "address": "Y"}),
        ("PATCH", f"/parkings/{pid}", {"name": "X"}),
        ("DELETE", f"/parkings/{pid}", None),
        ("PATCH", f"/spots/{spot}", {"status": "occupied"}),
        ("GET", f"/parkings/{pid}/reservations", None),
    ]
    for method, url, body in actions:
        assert client.request(method, url, json=body).status_code == 401
        assert client.request(method, url, json=body, headers=as_user(1)).status_code == 403
    assert client.get(f"/parkings/{pid}").json()["name"] == "Centre"


def test_booking_needs_a_login_and_is_always_for_oneself():
    pid = make_parking()
    url = f"/parkings/{pid}/reservations"
    assert client.post(url, json={"vehicle_id": 1}).status_code == 401
    # Un user_id ajouté dans la demande ne change rien : seul le jeton compte
    r = client.post(url, json={"user_id": 2, "vehicle_id": 1}, headers=as_user(1))
    assert (r.status_code, r.json()["user_id"]) == (201, 1)
    assert client.post(url, json={"vehicle_id": 2}, headers=as_user(1)).status_code == 404


def test_people_only_see_and_cancel_their_own_reservations():
    pid = make_parking()
    reservations = {uid: reserve(pid, uid).json()["id"] for uid in (1, 2)}
    assert [r["user_id"] for r in client.get("/reservations", headers=as_user(1)).json()] == [1]
    assert client.get("/reservations?user_id=2", headers=as_user(1)).status_code == 403
    other = f"/reservations/{reservations[2]}"
    assert client.get(other, headers=as_user(1)).status_code == 404
    assert client.delete(other, headers=as_user(1)).status_code == 404
    assert client.delete(other).status_code == 401
    assert client.get(other, headers=as_user(2)).status_code == 200
    assert len(admin.get("/reservations?user_id=2").json()) == 1
    assert admin.delete(other).status_code == 204
