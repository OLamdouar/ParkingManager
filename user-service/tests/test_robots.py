"""Protection contre les robots : limites par adresse, et calcul demandé à l'inscription."""
import hashlib
from itertools import count

import fakeredis
import pytest
import redis
from fastapi.testclient import TestClient

from src import config, rate_limit
from src.main import app
from src.services import proof

from tests.test_auth import ACCOUNT


@pytest.fixture(autouse=True)
def protections(monkeypatch):
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer())
    monkeypatch.setattr(rate_limit, "client", fake)
    monkeypatch.setattr(config, "RATE_LIMITS", True)
    monkeypatch.setattr(config, "PROOF_BITS", 8)
    return fake


class Broken:
    def __getattr__(self, name):
        raise redis.ConnectionError("arrêté")


client = TestClient(app)


def solve():
    question = client.get("/auth/challenge").json()
    n = 0
    while hashlib.sha256(f"{question['challenge']}{n}".encode()).digest()[0]:  # 8 bits à zéro
        n += 1
    return {"challenge": question["challenge"], "solution": n}


def register(email="a@example.com", answer=None, **headers):
    body = {**ACCOUNT, "email": email, "proof": answer or solve()}
    return client.post("/auth/register", json=body, headers=headers)


def log_in(address):
    body = {"email": "x@example.com", "password": "mauvais"}
    return client.post("/auth/login", json=body, headers={"X-Forwarded-For": address})


def test_sign_up_needs_the_calculation():
    assert client.post("/auth/register", json=ACCOUNT).status_code == 403
    good = solve()
    wrong = next(n for n in count() if not proof._solved(good["challenge"], n))
    assert register(answer={**good, "solution": wrong}).status_code == 403
    assert register(answer=good).status_code == 201


def test_an_answer_works_only_once():
    answer = solve()
    assert register("a@example.com", answer).status_code == 201
    assert register("b@example.com", answer).status_code == 403


def test_expired_or_foreign_challenge_is_refused(monkeypatch):
    monkeypatch.setattr(config, "PROOF_TTL", -1)
    assert register().status_code == 403
    # Un jeton de connexion est signé avec la même clé, mais ne sert pas de question
    monkeypatch.setattr(config, "PROOF_BITS", 1)
    from tests.login import token

    access = token(1)
    n = next(n for n in range(1000) if proof._solved(access, n))
    assert register(answer={"challenge": access, "solution": n}).status_code == 403


def test_challenge_is_not_a_login_token():
    challenge = client.get("/auth/challenge").json()["challenge"]
    assert client.get("/users/me", headers={"Cookie": f"access_token={challenge}"}).status_code == 401


def test_too_many_logins_from_one_address(monkeypatch):
    monkeypatch.setattr(config, "LOGIN_LIMIT", (3, 600))
    assert [log_in("1.1.1.1").status_code for _ in range(4)] == [401, 401, 401, 429]
    refused = log_in("1.1.1.1")
    assert 590 <= int(refused.headers["Retry-After"]) <= 600
    assert "10 minutes" in refused.json()["detail"]
    assert log_in("2.2.2.2").status_code == 401


def test_a_made_up_address_does_not_help(monkeypatch):
    """Seule la dernière adresse vient de la gateway ; le visiteur peut inventer les autres."""
    monkeypatch.setattr(config, "LOGIN_LIMIT", (2, 600))
    assert [log_in(f"9.9.9.{i}, 1.1.1.1").status_code for i in range(3)] == [401, 401, 429]


def test_insisting_does_not_extend_the_wait(monkeypatch, protections):
    monkeypatch.setattr(config, "LOGIN_LIMIT", (1, 600))
    log_in("1.1.1.1")
    key = protections.keys("rate:login:*")[0]
    protections.expire(key, 100)
    log_in("1.1.1.1")
    assert protections.ttl(key) <= 100


def test_too_many_sign_ups_from_one_address(monkeypatch):
    monkeypatch.setattr(config, "REGISTER_LIMIT", (2, 3600))
    codes = [register(f"{i}@example.com", **{"X-Forwarded-For": "1.1.1.1"}).status_code for i in range(3)]
    assert codes == [201, 201, 429]


def test_works_without_redis(monkeypatch):
    monkeypatch.setattr(rate_limit, "client", Broken())
    assert register().status_code == 201
    assert log_in("1.1.1.1").status_code == 401
