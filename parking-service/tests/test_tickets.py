"""Billet d'une réservation : un code impossible à deviner, qui ne vaut plus rien après l'annulation."""
import re

from sqlalchemy import text

from src.db import Session, create_tables, engine
from src.models import ReservationRow

from tests.login import as_user
from tests.test_reservations import client, fake_user_service, make_parking, reserve  # noqa: F401


def check(code, **who):
    return client.get(f"/reservations/code/{code}", **who)


def test_ticket_is_valid_until_the_reservation_is_cancelled(fake_user_service):  # noqa: F811
    pid = make_parking()
    car, moto = reserve(pid, vehicle_id=1).json(), reserve(pid, vehicle_id=2).json()
    assert re.fullmatch(r"[0-9A-F]{12}", car["code"]) and car["code"] != moto["code"]
    assert check(car["code"]).json() == car
    assert check(car["code"].lower()).status_code == 200  # tapé à la main
    client.delete(f"/reservations/{car['id']}")
    assert check(car["code"]).status_code == 404
    assert check(moto["code"]).status_code == 200


def test_only_an_administrator_checks_tickets(fake_user_service):  # noqa: F811
    code = reserve(make_parking()).json()["code"]
    assert check(code, headers=as_user(1)).status_code == 403
    assert check("000000000000").status_code == 404


def test_the_code_is_not_sent_to_other_services(fake_user_service, saved_events):  # noqa: F811
    code = reserve(make_parking()).json()["code"]
    assert code not in str(saved_events())


def test_reservations_made_before_get_a_code(fake_user_service):  # noqa: F811
    pid = make_parking()
    reserve(pid, vehicle_id=1), reserve(pid, vehicle_id=2)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE reservations DROP COLUMN code"))
    create_tables()
    create_tables()  # sans effet la deuxième fois
    with Session() as db:
        codes = {row.code for row in db.query(ReservationRow)}
    assert len(codes) == 2 and all(len(code) == 12 for code in codes)
