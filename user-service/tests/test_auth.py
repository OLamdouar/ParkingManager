"""Inscription, connexion et sessions, avec les cookies d'un vrai navigateur."""
from datetime import datetime, timedelta, timezone

import fakeredis
import pytest
import redis
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from src import config
from src.db import Session, create_tables, engine
from src.main import app
from src.models import SessionRow, UserRow
from src.services import accounts, login_guard

PASSWORD = "une phrase facile à retenir"
ACCOUNT = {"name": "Omar", "email": "omar@example.com", "password": PASSWORD}


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    monkeypatch.setattr(login_guard, "_client", fakeredis.FakeRedis(server=fakeredis.FakeServer()))
    monkeypatch.setattr(config, "COOKIE_PATH", "/")


def browser() -> TestClient:
    return TestClient(app, base_url="https://testserver")


def log_in(on, email="omar@example.com", password=PASSWORD):
    return on.post("/auth/login", json={"email": email, "password": password})


def test_register_then_use_the_account():
    b = browser()
    r = b.post("/auth/register", json={**ACCOUNT, "email": " Omar@Example.com "})
    assert r.status_code == 201
    assert "password" not in r.text and PASSWORD not in r.text
    assert b.get("/users/me").json()["email"] == "omar@example.com"
    assert browser().post("/auth/register", json=ACCOUNT).status_code == 409
    assert browser().get("/users/me").status_code == 401


def test_cookies_are_protected():
    cookies = browser().post("/auth/register", json=ACCOUNT).headers.get_list("set-cookie")
    assert len(cookies) == 2
    for cookie in cookies:
        assert {"httponly", "secure", "samesite=strict"} <= {p.strip().lower() for p in cookie.split(";")}


def test_password_and_session_are_never_stored_as_is():
    b = browser()
    b.post("/auth/register", json=ACCOUNT)
    with Session() as db:
        assert db.query(UserRow).one().password_hash.startswith("$argon2id$")
        assert db.query(SessionRow).one().token_hash != b.cookies["session_token"]


def test_weak_password_is_refused():
    assert browser().post("/auth/register", json={**ACCOUNT, "password": "court"}).status_code == 422


def test_login_and_wrong_password():
    browser().post("/auth/register", json=ACCOUNT)
    b = browser()
    wrong = log_in(b, password="mauvais mot de passe")
    unknown = log_in(b, email="inconnu@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()  # ne dit pas si le compte existe
    assert log_in(b, email="OMAR@example.com").status_code == 200
    assert b.get("/users/me").status_code == 200


def test_too_many_wrong_passwords_block_the_account_for_a_while(monkeypatch):
    monkeypatch.setattr(config, "MAX_LOGIN_FAILURES", 3)
    for email in ("omar@example.com", "lina@example.com"):
        browser().post("/auth/register", json={**ACCOUNT, "email": email})
    log_in(browser(), password="mauvais")
    assert log_in(browser()).status_code == 200  # une réussite remet le compteur à zéro
    assert [log_in(browser(), password="mauvais").status_code for _ in range(4)] == [401, 401, 401, 429]
    assert log_in(browser()).status_code == 429
    assert log_in(browser(), email="lina@example.com").status_code == 200


def test_login_works_without_redis(monkeypatch):
    class Broken:
        def __getattr__(self, name):
            raise redis.ConnectionError("arrêté")

    browser().post("/auth/register", json=ACCOUNT)
    monkeypatch.setattr(login_guard, "_client", Broken())
    assert log_in(browser(), password="mauvais").status_code == 401
    assert log_in(browser()).status_code == 200


def test_expired_token_is_renewed_without_the_password():
    b = browser()
    b.post("/auth/register", json=ACCOUNT)
    b.cookies.delete("access_token")
    assert b.get("/users/me").status_code == 401
    assert b.post("/auth/refresh").json()["email"] == "omar@example.com"
    assert b.get("/users/me").status_code == 200


def test_logout_ends_the_session_of_this_device_only():
    phone, computer = browser(), browser()
    phone.post("/auth/register", json=ACCOUNT)
    log_in(computer)
    stolen = phone.cookies["session_token"]
    assert phone.post("/auth/logout").status_code == 204
    assert phone.get("/users/me").status_code == 401
    thief = browser()
    thief.cookies.set("session_token", stolen)
    assert thief.post("/auth/refresh").status_code == 401
    assert computer.post("/auth/refresh").status_code == 200


def test_old_or_unknown_session_is_refused():
    b = browser()
    assert b.post("/auth/refresh").status_code == 401
    b.post("/auth/register", json=ACCOUNT)
    with Session.begin() as db:
        db.execute(update(SessionRow).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
    assert b.post("/auth/refresh").status_code == 401


def test_deleting_the_account_ends_its_sessions():
    b, other_device = browser(), browser()
    uid = b.post("/auth/register", json=ACCOUNT).json()["id"]
    log_in(other_device)
    assert b.delete(f"/users/{uid}").status_code == 204
    assert b.get("/users/me").status_code == 401
    assert other_device.post("/auth/refresh").status_code == 401


def test_admin_account_is_created_once_and_never_changed(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_EMAIL", "Admin@example.com")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "premier mot de passe")
    accounts.create_admin()
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "autre mot de passe")
    accounts.create_admin()
    b = browser()
    assert log_in(b, "admin@example.com", "autre mot de passe").status_code == 401
    admin = log_in(b, "admin@example.com", "premier mot de passe").json()
    assert admin["is_admin"] is True
    assert len(b.get("/users").json()) == 1
    assert b.delete(f"/users/{admin['id']}").status_code == 409


def test_old_table_is_upgraded_without_losing_data():
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users DROP COLUMN password_hash, DROP COLUMN is_admin"))
        conn.execute(text("INSERT INTO users (name, email) VALUES ('Ancien', 'ancien@example.com')"))
    create_tables()
    create_tables()  # sans effet la deuxième fois
    with Session() as db:
        assert db.query(UserRow).one().name == "Ancien"
    # Sans mot de passe, personne ne peut entrer dans cet ancien profil
    assert log_in(browser(), "ancien@example.com", "").status_code == 401
