"""Se comporte comme un robot, et vérifie qu'il est arrêté.

    docker compose up -d --build --wait
    python scripts/bot_test.py                        # http://127.0.0.1:8080

Seulement sur l'environnement de développement : le script atteint les limites, puis efface les
compteurs dans Redis. Il supprime aussi les comptes et le parking qu'il a créés.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from proof import solve

BASE = "http://127.0.0.1:8080/api"
RUN = uuid.uuid4().hex[:6].upper()
ADMIN = {"email": "admin@example.com", "password": os.getenv("ADMIN_PASSWORD", "admin-dev-only")}
failures = 0


def call(method, path, body=None, cookie="", **headers):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "Cookie": cookie, **headers}
    try:
        reply = urllib.request.urlopen(urllib.request.Request(BASE + path, data, headers, method=method), timeout=15)
    except urllib.error.HTTPError as error:
        reply = error
    raw = reply.read()
    cookies = [c.split(";")[0] for c in reply.headers.get_all("Set-Cookie") or []]
    access = next((c for c in cookies if c.startswith("access_token=")), "")
    return reply.status, json.loads(raw) if raw else None, access


def check(ok, label):
    global failures
    failures += not ok
    print(f"  {'ok  ' if ok else 'ÉCHEC'} {label}", flush=True)


def forget_counters():
    script = "for _, k in ipairs(redis.call('keys', 'rate:*')) do redis.call('del', k) end"
    subprocess.run(["docker", "compose", "exec", "-T", "redis-cache", "redis-cli", "eval", script, "0"], check=True, capture_output=True)


def account(i, **extra):
    return {"name": "Robot", "email": f"robot-{RUN}-{i}@example.com", "password": uuid.uuid4().hex, **extra}


forget_counters()
created = []
_, _, admin = call("POST", "/auth/login", ADMIN)
if not admin:
    sys.exit("Connexion administrateur refusée : préciser ADMIN_PASSWORD")
_, parking, _ = call("POST", "/parkings", {"name": f"Stade {RUN}", "address": "-", "car_spots": 100}, admin)
try:
    print("Créer des comptes en série")
    check(call("POST", "/auth/register", account(0))[0] == 403, "sans le calcul : refusé")
    proof = solve(call("GET", "/auth/challenge")[1])
    status, user, robot = call("POST", "/auth/register", account(1, proof=proof))
    created.append((user["id"], robot))
    check(status == 201, "avec le calcul : accepté, comme une vraie personne")
    check(call("POST", "/auth/register", account(2, proof=proof))[0] == 403, "même réponse une deuxième fois : refusé")
    start = time.monotonic()
    codes = Counter()
    for i in range(3, 25):  # le robot invente une adresse différente à chaque fois
        answer = solve(call("GET", "/auth/challenge")[1])
        status, user, cookie = call("POST", "/auth/register", account(i, proof=answer), **{"X-Forwarded-For": f"10.9.8.{i}"})
        codes[status] += 1
        if status == 201:
            created.append((user["id"], cookie))
    each = (time.monotonic() - start) / 22
    check(codes[429] > 0, f"{codes[201]} comptes de plus, puis bloqué ({codes[429]} refus), malgré de fausses adresses")
    print(f"       {each:.2f} s de calcul par essai")

    print("Prendre toutes les places")
    plates = [{"plate": f"{RUN}-{i}", "vehicle_type": "car"} for i in range(30)]
    uid = created[0][0]
    cars = [call("POST", f"/users/{uid}/vehicles", plate, robot)[1]["id"] for plate in plates]
    with ThreadPoolExecutor(10) as pool:
        url = f"/parkings/{parking['id']}/reservations"
        codes = Counter(pool.map(lambda car: call("POST", url, {"vehicle_id": car}, robot)[0], cars))
    check(codes[201] == 5, f"30 demandes simultanées pour 100 places : {codes[201]} places obtenues")
    check(codes[429] == 10, f"{codes[409]} refus (trop de réservations), puis {codes[429]} (trop de demandes)")
    check(call("GET", "/parkings")[0] == 200, "les autres visiteurs peuvent toujours lire")

    print("Essayer des mots de passe sur beaucoup de comptes")
    with ThreadPoolExecutor(10) as pool:
        codes = Counter(pool.map(lambda i: call("POST", "/auth/login", {"email": f"{i}@example.com", "password": "x"})[0], range(70)))
    check(codes[429] >= 11, f"{codes[401]} essais, puis bloqué ({codes[429]} refus)")
finally:
    for uid, cookie in created:
        call("DELETE", f"/users/{uid}", cookie=cookie)
    call("DELETE", f"/parkings/{parking['id']}", cookie=admin)
    forget_counters()

print(f"\n{failures} échec(s)" if failures else "\nLe robot est arrêté")
sys.exit(1 if failures else 0)
