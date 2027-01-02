"""Vérifie la sécurité de l'application déployée sur Kubernetes (environ 1 minute).

    python -X utf8 scripts/security_test.py [url]        (par défaut https://127.0.0.1)

Des pods temporaires essaient chaque connexion, permise ou interdite. Ils se font passer
pour le service Parking avec une protection en moins à chaque fois, pour tester chaque
couche séparément : réseau, chiffrement, identité.
Les utilisateurs et le parking créés par le test sont supprimés à la fin ; leurs notifications restent.
"""
import base64
import json
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

from proof import solve

URL = (sys.argv[1] if len(sys.argv) > 1 else "https://127.0.0.1").rstrip("/")
NAMESPACE = "parking-manager"
RUN = uuid.uuid4().hex[:6]
failures = []

# Exécuté dans les pods. « ouvert » : le service visé a vraiment répondu
# (avec Istio, une connexion TCP réussie ne prouve rien : c'est le proxy local qui l'accepte).
PROBE = r"""
import json, socket, time, urllib.error, urllib.request
import grpc, psycopg
from src.generated import user_pb2, user_pb2_grpc

def raw(host, port, message):
    with socket.create_connection((host, port), 3) as s:
        s.settimeout(3)
        s.sendall(message)
        return bool(s.recv(20))

def http(host, port):
    path = "/" if host == "frontend" else "/health"
    return urllib.request.urlopen(f"http://{host}:{port}{path}", timeout=4).status == 200

def users(host, port):
    with grpc.insecure_channel(f"{host}:{port}") as channel:
        user_pb2_grpc.UserServiceStub(channel).ListVehicles(
            user_pb2.ListVehiclesRequest(user_id=1), timeout=4)
    return True

def attempt(check, *args):
    try:
        return "ouvert" if check(*args) else "bloqué"
    except grpc.RpcError as e:
        # NOT_FOUND vient du service lui-même : il a bien été atteint
        return "ouvert" if e.code() == grpc.StatusCode.NOT_FOUND else "bloqué"
    except Exception:
        return "bloqué"

def dev_password():
    try:
        psycopg.connect("host=parking-db user=parking_service password=dev dbname=parkings", connect_timeout=4)
        return "accepté"
    except psycopg.OperationalError as e:
        return "refusé" if "password authentication failed" in str(e) else f"non testé : {e}"

def redis_without_password():
    with socket.create_connection(("redis", 6379), 3) as s:
        s.settimeout(3)
        s.sendall(b"PING\r\n")
        return "refusé" if b"NOAUTH" in s.recv(100) else "accepté"

time.sleep(4)  # le temps que les règles réseau connaissent ce nouveau pod
PG = bytes([0, 0, 0, 8, 4, 210, 22, 47])  # demande de connexion chiffrée : PostgreSQL répond S ou N
result = {
    "parking-db": attempt(raw, "parking-db", 5432, PG),
    "user-db": attempt(raw, "user-db", 5432, PG),
    "notification-db": attempt(raw, "notification-db", 5432, PG),
    "redis": attempt(raw, "redis", 6379, b"PING\r\n"),
    "redis-cache": attempt(raw, "redis-cache", 6379, b"PING\r\n"),
    "user-service gRPC": attempt(users, "user-service", 50051),
    "user-service REST": attempt(http, "user-service", USER_PORT),
    "notification-service": attempt(http, "notification-service", NOTIFICATION_PORT),
    "frontend": attempt(http, "frontend", 80),
}
if result["parking-db"] == "ouvert":
    result["dev"] = dev_password()
    result["redis sans mot de passe"] = redis_without_password()
print("RESULTAT " + json.dumps(result))
"""
ALLOWED = {"parking-db", "redis", "redis-cache", "user-service gRPC"}  # ce que le service Parking a le droit de joindre
LINKS = ALLOWED | {"user-db", "notification-db", "user-service REST", "notification-service", "frontend"}

# nom -> (étiquette app, compte de service, proxy Istio, connexions qui doivent marcher)
PODS = {
    "service-parking": ("parking-service", "parking-service", True, ALLOWED),
    "mauvaise-identite": ("parking-service", "default", True, set()),
    "non-chiffre": ("parking-service", "default", False, set()),
    "inconnu": ("intrus", "default", False, set()),
}


def kubectl(*args, stdin=None):
    return subprocess.run(
        ["kubectl", "-n", NAMESPACE, *args], input=stdin, capture_output=True, text=True, encoding="utf-8"
    )


def check(ok, label):
    print(f"  {'OK   ' if ok else 'ÉCHEC'} {label}", flush=True)
    if not ok:
        failures.append(label)


def service_ports():
    services = json.loads(kubectl("get", "services", "-o", "json").stdout)["items"]
    return {s["metadata"]["name"]: [p["port"] for p in s["spec"]["ports"]] for s in services}


def probe(name, code, image):
    app, account, proxy, _ = PODS[name]
    pod = f"test-{name}-{RUN}"
    body = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": pod,
            "labels": {"app": app, "test": RUN},
            "annotations": {"sidecar.istio.io/inject": str(proxy).lower()},
        },
        "spec": {
            "serviceAccountName": account,
            "automountServiceAccountToken": False,
            "restartPolicy": "Never",
            "containers": [
                {
                    "name": "probe",
                    "image": image,
                    "imagePullPolicy": "IfNotPresent",
                    "command": ["python", "-c", code],
                    # Jamais prêt : le Service parking-service ne lui envoie donc aucune requête
                    "readinessProbe": {"exec": {"command": ["false"]}},
                }
            ],
        },
    }
    created = kubectl("create", "-f", "-", stdin=json.dumps(body))
    if created.returncode:
        return {"erreur": created.stderr}
    deadline = time.time() + 75
    while time.time() < deadline:
        logs = kubectl("logs", pod, "-c", "probe").stdout or ""
        for line in logs.splitlines():
            if line.startswith("RESULTAT "):
                return json.loads(line.removeprefix("RESULTAT "))
        time.sleep(1)
    return {"erreur": kubectl("logs", pod, "-c", "probe").stdout[-500:]}


def can(account, verb, resource):
    user = f"--as=system:serviceaccount:{NAMESPACE}:{account}"
    return kubectl("auth", "can-i", verb, resource, user).stdout.strip() == "yes"


def request(method, path, body=None, cookie=""):
    # Certificat auto-signé : on ne peut pas le vérifier ici
    context = ssl._create_unverified_context()
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", "Cookie": cookie}
    req = urllib.request.Request(URL + path, data, headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10, context=context) as r:
            raw = r.read()
            is_json = "json" in r.headers.get("Content-Type", "")
            return r.status, json.loads(raw) if raw and is_json else None, r.headers
    except urllib.error.HTTPError as e:
        return e.code, None, e.headers


def access_cookie(headers):
    """Le jeton posé par la connexion, comme le renverrait un navigateur."""
    return next(c.split(";")[0] for c in headers.get_all("Set-Cookie") if c.startswith("access_token="))


def register(name):
    account = {"name": name, "email": f"{name}-{RUN}@example.com", "password": uuid.uuid4().hex}
    status, _, _ = request("POST", "/api/auth/register", account)
    check(status == 403, f"inscription sans le calcul anti-robots : refusée ({status})")
    account["proof"] = solve(request("GET", "/api/auth/challenge")[1])
    _, user, headers = request("POST", "/api/auth/register", account)
    return user["id"], access_cookie(headers), headers


def admin_cookie():
    secret = json.loads(kubectl("get", "secret", "admin-account", "-o", "json").stdout)["data"]
    email, password = (base64.b64decode(secret[k]).decode() for k in ("ADMIN_EMAIL", "ADMIN_PASSWORD"))
    status, _, headers = request("POST", "/api/auth/login", {"email": email, "password": password})
    if status != 200:
        sys.exit(f"Connexion administrateur refusée ({status})")
    return access_cookie(headers)


def test_application():
    """Un parcours complet, il traverse toutes les connexions permises, puis les droits de chacun."""
    admin = admin_cookie()
    created = []
    try:
        user, cookie, headers = register("test")
        created.append((f"/api/users/{user}", cookie))
        other, other_cookie, _ = register("autre")
        created.append((f"/api/users/{other}", other_cookie))
        _, car, _ = request(
            "POST", f"/api/users/{user}/vehicles", {"plate": f"T-{RUN}", "vehicle_type": "car"}, cookie
        )
        parking = {"name": f"Test {RUN}", "address": "Test", "car_spots": 1}
        _, parking, _ = request("POST", "/api/parkings", parking, admin)
        created.append((f"/api/parkings/{parking['id']}", admin))
        url = f"/api/parkings/{parking['id']}/reservations"
        status, booking, _ = request("POST", url, {"vehicle_id": car["id"]}, cookie)
        check(status == 201, "réservation créée (gateway, REST, gRPC, bases)")
        found = []
        for _ in range(20):
            _, found, _ = request("GET", "/api/notifications", cookie=cookie)
            if found:
                break
            time.sleep(0.5)
        check(len(found) == 1, "notification reçue (Redis)")

        print("Connexion")
        safe = all(
            word in c.lower() for c in headers.get_all("Set-Cookie") for word in ("httponly", "secure", "samesite=strict")
        )
        check(safe, "cookies en HTTPS seulement, illisibles en JavaScript, jamais envoyés par un autre site")
        mine = f"/api/reservations/{booking['id']}"
        head, _, signature = cookie.split(".")
        payload = {"iss": "user-service", "sub": str(user), "admin": True, "exp": time.time() + 600}
        payload = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        for label, expected, args in (
            ("réservations sans connexion", 401, ("GET", "/api/reservations")),
            ("réserver sans connexion", 401, ("POST", url, {"vehicle_id": car["id"]})),
            ("jeton modifié", 401, ("GET", "/api/reservations", None, f"{head}.{payload}.{signature}")),
            ("voir la réservation d'un autre", 404, ("GET", mine, None, other_cookie)),
            ("annuler la réservation d'un autre", 404, ("DELETE", mine, None, other_cookie)),
            ("notifications d'un autre", 403, ("GET", f"/api/notifications?user_id={user}", None, other_cookie)),
            ("véhicules d'un autre", 403, ("GET", f"/api/users/{user}/vehicles", None, other_cookie)),
            ("liste des utilisateurs", 403, ("GET", "/api/users", None, cookie)),
            ("créer un parking sans être administrateur", 403, ("POST", "/api/parkings", {"name": "X", "address": "X"}, cookie)),
            ("supprimer un parking sans être administrateur", 403, ("DELETE", f"/api/parkings/{parking['id']}", None, cookie)),
        ):
            status, _, _ = request(*args)
            check(status == expected, f"{label} : refusé ({status})")
    finally:
        for path, owner in reversed(created):
            request("DELETE", path, cookie=owner)


def test_private_key():
    items = json.loads(kubectl("get", "deployments,statefulsets", "-o", "json").stdout)["items"]
    readers = {i["metadata"]["name"] for i in items if '"jwt-private"' in json.dumps(i["spec"])}
    check(readers == {"user-service"}, f"clé qui signe les jetons : lue seulement par {', '.join(readers)}")


def main():
    ports = service_ports()
    rest = [p for p in ports["user-service"] if p != 50051][0]
    code = PROBE.replace("USER_PORT", str(rest)).replace("NOTIFICATION_PORT", str(ports["notification-service"][0]))
    deployment = json.loads(kubectl("get", "deployment", "parking-service", "-o", "json").stdout)
    image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]

    with ThreadPoolExecutor(len(PODS)) as pool:
        probes = {name: pool.submit(probe, name, code, image) for name in PODS}

        print("Application, à travers la gateway HTTPS")
        test_application()
        test_private_key()
        status, _, headers = request("GET", "/")
        check(status == 200 and "content-security-policy" in headers, "en-têtes de sécurité présents")

        print("Droits dans Kubernetes")
        check(can("viewer", "get", "pods") and can("viewer", "get", "pods/log"), "viewer : lit les pods et les logs")
        check(can("deployer", "patch", "deployments/user-service"), "deployer : met à jour un service")
        forbidden = [
            ("viewer", "patch", "deployments/user-service"),
            ("viewer", "delete", "pods"),
            ("deployer", "delete", "deployments/user-service"),
            ("deployer", "patch", "statefulsets/user-db"),
            *((account, "get", "secrets") for account in ("viewer", "deployer", "default", "parking-service")),
            *((account, "get", "pods") for account in ("default", "parking-service", "frontend")),
        ]
        for account, verb, resource in forbidden:
            check(not can(account, verb, resource), f"{account} : {verb} {resource} refusé")

        for name, (_, _, _, allowed) in PODS.items():
            print(f"Pod « {name} »")
            result = probes[name].result()
            if "erreur" in result:
                check(False, f"{name} : pas de résultat. {result['erreur']}")
                continue
            for link in sorted(LINKS):
                expected = "ouvert" if link in allowed else "bloqué"
                check(result[link] == expected, f"{link} : {result[link]} (attendu : {expected})")
            if allowed:
                check(result.get("dev") == "refusé", f"ancien mot de passe « dev » : {result.get('dev')}")
                without = result.get("redis sans mot de passe")
                check(without == "refusé", f"Redis sans mot de passe : {without}")


if __name__ == "__main__":
    try:
        main()
    finally:
        # Seulement les pods de ce test, repérés par leur étiquette
        kubectl("delete", "pod", "-l", f"test={RUN}", "--wait=false")
    print(f"\n{len(failures)} échec(s)" if failures else "\nTout est conforme")
    sys.exit(bool(failures))
