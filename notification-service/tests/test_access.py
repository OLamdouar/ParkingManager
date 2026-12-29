"""Qui a le droit de faire quoi."""
import base64
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from src.main import app
from src.services.notifications import handle_event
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
    r = client.get("/notifications", headers={"Cookie": f"access_token={bad}"})
    assert (r.status_code, r.json()["detail"]) == (401, "Session expirée")
    assert client.get("/notifications", headers={"Cookie": f"access_token={token(1, key=KEY)}"}).status_code != 401


def test_login_is_required():
    for url in ("/notifications", "/notifications/1"):
        assert client.get(url).status_code == 401
    assert client.get("/health").status_code == 200


def test_people_only_see_their_own_notifications():
    for user_id in (1, 2):
        handle_event(json.dumps({"event": "reservation.created", "user_id": user_id}))
    mine = client.get("/notifications", headers=as_user(1)).json()
    assert [n["user_id"] for n in mine] == [1]
    assert client.get("/notifications?user_id=2", headers=as_user(1)).status_code == 403
    assert client.get(f"/notifications/{mine[0]['id'] + 1}", headers=as_user(1)).status_code == 404
    assert len(client.get("/notifications?user_id=2", headers=as_user(1, admin=True)).json()) == 1
