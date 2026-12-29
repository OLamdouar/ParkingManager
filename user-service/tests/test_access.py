"""Qui a le droit de faire quoi."""
import base64
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from src.main import app
from tests.login import KEY, as_user, token

client = TestClient(app)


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
    r = client.get("/users/me", headers={"Cookie": f"access_token={bad}"})
    assert (r.status_code, r.json()["detail"]) == (401, "Session expirée")
    assert client.get("/users/me", headers={"Cookie": f"access_token={token(1, key=KEY)}"}).status_code != 401


def register(email):
    account = {"name": "Omar", "email": email, "password": "mot-de-passe-test"}
    return TestClient(app).post("/auth/register", json=account).json()["id"]


def test_people_only_reach_their_own_data():
    me, other = register("moi@example.com"), register("autre@example.com")
    car = {"plate": "AB-123-CD", "vehicle_type": "car"}
    vehicle = client.post(f"/users/{other}/vehicles", json=car, headers=as_user(other)).json()["id"]
    for method, url, body, refused in [
        ("GET", "/users", None, 403),
        ("GET", f"/users/{other}", None, 403),
        ("PATCH", f"/users/{other}", {"name": "X"}, 403),
        ("DELETE", f"/users/{other}", None, 403),
        ("GET", f"/users/{other}/vehicles", None, 403),
        ("POST", f"/users/{other}/vehicles", {"plate": "XX-1", "vehicle_type": "car"}, 403),
        ("GET", f"/vehicles/{vehicle}", None, 404),
        ("DELETE", f"/vehicles/{vehicle}", None, 404),
    ]:
        assert client.request(method, url, json=body).status_code == 401, (method, url)
        r = client.request(method, url, json=body, headers=as_user(me))
        assert r.status_code == refused, (method, url)
    assert client.get("/users/me", headers=as_user(me)).json()["email"] == "moi@example.com"
    assert client.get(f"/vehicles/{vehicle}", headers=as_user(other)).status_code == 200


def test_nobody_can_make_themselves_admin():
    account = {
        "name": "X", "email": "x@example.com", "password": "mot-de-passe-test", "is_admin": True
    }
    created = TestClient(app).post("/auth/register", json=account).json()
    assert created["is_admin"] is False
    r = client.patch(f"/users/{created['id']}", json={"is_admin": True}, headers=as_user(created["id"]))
    assert r.json()["is_admin"] is False
