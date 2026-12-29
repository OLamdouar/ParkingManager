"""Arrête brutalement chaque composant à tour de rôle et vérifie que rien n'est perdu.

    docker compose up -d --build --wait
    python scripts/failure_test.py                      # projet Compose par défaut
    python scripts/failure_test.py <projet> <url>       # autre projet, autre gateway

Durée : moins d'une minute. Le script crée ses propres utilisateurs et parkings, et les supprime.
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

PROJECT = sys.argv[1] if len(sys.argv) > 1 else "parking-manager"
BASE = (sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8080") + "/api"  # pas localhost : +2 s par requête sous Windows
MAX_WAIT = 5  # secondes, la limite de l'interface : même une erreur doit arriver avant

failures = []
expected = {}  # id de réservation -> événements attendus


def call(method, path, body=None, **headers):
    request = urllib.request.Request(
        BASE + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", **headers},
    )
    start = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            status, raw = reply.status, reply.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    duration = time.monotonic() - start
    if duration > MAX_WAIT:
        check(False, f"{method} {path} a répondu en {duration:.1f} s")
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


def check(ok, label):
    print(f"  {'ok  ' if ok else 'ÉCHEC'} {label}", flush=True)
    if not ok:
        failures.append(label)


def together(*checks):
    """Vérifications indépendantes, faites en même temps."""
    with ThreadPoolExecutor() as pool:
        for ok, (_, label) in zip(pool.map(lambda c: c[0](), checks), checks):
            check(ok, label)


def wait_until(condition, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.2)
    return False


def docker(action, *services):
    names = [f"{PROJECT}-{s}-1" for s in services]
    subprocess.run(["docker", action, *names], check=True, capture_output=True)


@contextmanager
def stopped(*services):
    print(f"{', '.join(services)} : arrêt brutal")
    start = time.monotonic()
    docker("kill", *services)
    try:
        yield
    finally:
        docker("start", *services)
        print(f"  ({', '.join(services)} : {time.monotonic() - start:.0f} s)")


run = uuid.uuid4().hex[:6].upper()
_, user = call("POST", "/users", {"name": "Test de panne", "email": f"{run}@example.com"})
_, parking = call(
    "POST", "/parkings", {"name": f"Panne {run}", "address": "-", "car_spots": 20}
)
vehicles = [
    call("POST", f"/users/{user['id']}/vehicles", {"plate": f"{run}-{i}", "vehicle_type": "car"})[1]
    for i in range(4)
]


def reserve(i, key=None):
    headers = {"Idempotency-Key": key} if key else {}
    status, reservation = call(
        "POST",
        f"/parkings/{parking['id']}/reservations",
        {"user_id": user["id"], "vehicle_id": vehicles[i]["id"]},
        **headers,
    )
    if status == 201:
        expected.setdefault(reservation["id"], ["reservation.created"])
    return status, reservation


def notifications():
    status, found = call("GET", f"/notifications?user_id={user['id']}")
    return found if status == 200 else None


def received(reservation_id, event="reservation.created"):
    return any(
        n["event"] == event and n["data"]["reservation_id"] == reservation_id
        for n in notifications() or []
    )


def works(path):
    return call("GET", path)[0] == 200


with stopped("notification-service"):
    status, first = reserve(0)
    check(status == 201, "la réservation réussit")
    check(call("GET", "/notifications")[0] in (502, 503, 504), "les notifications répondent une erreur")
    time.sleep(1.5)  # l'événement est maintenant dans Redis
    with stopped("redis"):
        status, second = reserve(1)
        check(status == 201, "la réservation réussit aussi sans Redis")
check(wait_until(lambda: received(first["id"])), "l'événement écrit sur le disque de Redis est reçu")
check(wait_until(lambda: received(second["id"])), "l'événement gardé par parking-service est reçu")

with stopped("redis-cache"):
    path = f"/parkings/{parking['id']}/availability"
    before = call("GET", path)[1]["availability"]["car"]["free"]
    status, extra = reserve(3)
    after = call("GET", path)[1]["availability"]["car"]["free"]
    check(status == 201 and after == before - 1, "sans le cache, tout est lu dans la base")
    call("DELETE", f"/reservations/{extra['id']}")
    expected[extra["id"]].append("reservation.cancelled")

key = uuid.uuid4().hex
with stopped("user-service"):
    check(reserve(2, key)[0] == 503, "une nouvelle réservation répond 503")
    check(works("/parkings"), "les parkings fonctionnent")
    check(call("DELETE", f"/reservations/{first['id']}")[0] == 204, "l'annulation fonctionne")
    expected[first["id"]].append("reservation.cancelled")
check(wait_until(lambda: reserve(2, key)[0] == 201), "la même demande réussit ensuite")
status, third = reserve(2, key)
check(status == 201, "répétée, elle renvoie la même réservation")

with stopped("user-db", "notification-db"):
    together(
        (lambda: call("GET", "/users")[0] == 503, "les utilisateurs répondent 503"),
        (lambda: call("GET", "/notifications")[0] == 503, "les notifications répondent 503"),
        (lambda: reserve(3)[0] == 503, "une nouvelle réservation répond 503"),
        (lambda: works("/parkings"), "les parkings fonctionnent"),
    )
    call("DELETE", f"/reservations/{third['id']}")
    expected[third["id"]].append("reservation.cancelled")
together(
    (lambda: wait_until(lambda: works("/users")), "les utilisateurs reviennent"),
    (
        lambda: wait_until(lambda: received(third["id"], "reservation.cancelled")),
        "l'événement est enregistré au retour de la base",
    ),
)

with stopped("parking-db"):
    together(
        # Pas /parkings : le cache peut encore répondre pendant quelques secondes
        (lambda: call("GET", "/reservations")[0] == 503, "les réservations répondent 503"),
        (lambda: works("/users") and notifications() is not None, "le reste fonctionne"),
    )
check(wait_until(lambda: works("/parkings")), "les parkings reviennent")

with stopped("parking-service"):
    status, _ = call("DELETE", f"/vehicles/{vehicles[1]['id']}")
    check(status == 204, "la suppression d'un véhicule réussit")
    expected[second["id"]].append("reservation.cancelled")
check(
    wait_until(lambda: received(second["id"], "reservation.cancelled")),
    "sa réservation est annulée au retour du service",
)

print("Bilan")
_, remaining = call("GET", f"/reservations?user_id={user['id']}")
call("DELETE", f"/users/{user['id']}")
for reservation in remaining:
    expected[reservation["id"]].append("reservation.cancelled")
total = sum(len(events) for events in expected.values())
wait_until(lambda: len(notifications() or []) >= total)
time.sleep(1)  # un doublon éventuel arriverait maintenant
got = sorted((n["data"]["reservation_id"], n["event"]) for n in notifications())
want = sorted((rid, event) for rid, events in expected.items() for event in events)
check(got == want, f"{total} événements attendus, chacun reçu exactement une fois ({len(got)} reçus)")
_, places = call("GET", f"/parkings/{parking['id']}/availability")
check(places["availability"]["car"]["free"] == 20, "toutes les places sont de nouveau libres")
call("DELETE", f"/parkings/{parking['id']}")

print(f"\n{len(failures)} échec(s)" if failures else "\nTout est vérifié")
sys.exit(1 if failures else 0)
