"""Lance les tests de charge, un par un, et enregistre les mesures. Voir load-tests/README.md.

    python -X utf8 load-tests/run.py --smoke                    essai rapide : tout fonctionne ?
    python -X utf8 load-tests/run.py --session nuit-1           la vraie nuit de tests (environ 6 h)
    python -X utf8 load-tests/run.py --session nuit-1 --setups C D --scenarios stadium
    python -X utf8 load-tests/run.py --session nuit-1 --recompute    recalcule les chiffres, sans rien relancer

Relancer la même session continue où elle s'est arrêtée : un test réussi n'est jamais refait.

Tout se passe à part des données normales : namespace `parking-load` sur Kubernetes, projet
`parking-load` dans Docker. Les bases de ces deux environnements sont vidées avant chaque test.
"""
import argparse
import csv
import gzip
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import setup_cluster  # noqa: E402

LOAD = "parking-load"  # namespace et projet Docker réservés aux tests
K6 = "grafana/k6:2.4.0"
K6_CPUS = "14,15"  # un cœur physique (2 threads) réservé à k6
# La même version partout, celle de k8s/base : d'un montage à l'autre, seule la configuration change
VERSION = re.search(r"newTag: ([\d.]+)", (ROOT / "k8s/base/kustomization.yaml").read_text(encoding="utf-8"))[1]

# Étape A : cœurs et processus de parking-service. B : pods. C : autoscaling. D : C + cache.
SETUPS = {
    "A1": {"cores": 1, "workers": 1},
    "A2": {"cores": 2, "workers": 2},
    "A3": {"cores": 3, "workers": 3},
    "B1": {"pods": 1, "k8s": "fixed"},
    "B2": {"pods": 2, "k8s": "fixed"},
    "B4": {"pods": 4, "k8s": "fixed"},
    "C": {"pods": 2, "k8s": "autoscaling"},
    "D": {"pods": 2, "k8s": "cache"},
}
SCENARIOS = ("normal", "stadium")

# Données de départ, identiques pour tous les tests
USERS = 40_000  # un véhicule chacun
PASSWORD = "mot-de-passe-des-tests"  # le même pour tous : ces comptes n'existent que dans les bases des tests
TOKENS = HERE / ".tokens"  # ignoré par Git
STADIUM_PARKINGS, STADIUM_SPOTS = 4, 300
OTHER_PARKINGS, OTHER_SPOTS = 46, 40
SEED = {
    "user-db": f"""
        TRUNCATE users, vehicles, sessions, outbox RESTART IDENTITY CASCADE;
        INSERT INTO users (name, email, password_hash)
        SELECT 'User ' || i, 'user' || i || '@load.test', :'password_hash' FROM generate_series(1, {USERS}) i;
        INSERT INTO vehicles (user_id, plate, vehicle_type) SELECT i, 'LT-' || i, 'car' FROM generate_series(1, {USERS}) i;
        ANALYZE;""",
    "parking-db": f"""
        TRUNCATE parkings, spots, reservations, reservation_requests, outbox RESTART IDENTITY CASCADE;
        INSERT INTO parkings (name, address, car_spots, motorcycle_spots)
        SELECT CASE WHEN i <= {STADIUM_PARKINGS} THEN 'Stade ' ELSE 'Ville ' END || i, 'Rue ' || i,
               CASE WHEN i <= {STADIUM_PARKINGS} THEN {STADIUM_SPOTS} ELSE {OTHER_SPOTS} END, 0
        FROM generate_series(1, {STADIUM_PARKINGS + OTHER_PARKINGS}) i;
        INSERT INTO spots (parking_id, number, vehicle_type, status)
        SELECT p.id, n, 'car', 'free' FROM parkings p, generate_series(1, p.car_spots) n ORDER BY p.id, n;
        ANALYZE;""",
    "notification-db": "TRUNCATE notifications RESTART IDENTITY; ANALYZE;",
}
SERVICES = ("parking-service", "user-service", "notification-service")
CREATED = "SELECT count(*) FROM notifications WHERE event = 'reservation.created'"
CACHE_TTL = 5  # comme dans parking-service
SECONDS = 5  # durée d'une ligne du fichier « timeline »
# Partie du test qui compte, en secondes : le pic de `stadium`, sans le calme avant et après
BUSY = {"normal": (0, 180), "stadium": (40, 160)}


def log(message):
    print(f"{datetime.now():%H:%M:%S} {message}", flush=True)


def run(*args, stdin=None, env=None, check=True, timeout=600):
    result = subprocess.run(
        [str(a) for a in args],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env={**os.environ, "MSYS_NO_PATHCONV": "1", **(env or {})},
    )
    if check and result.returncode:
        raise RuntimeError(f"{' '.join(map(str, args[:5]))} : {(result.stderr or result.stdout)[-600:]}")
    return result.stdout


def kubectl(*args, **kwargs):
    return run("kubectl", "-n", LOAD, *args, **kwargs)


class Docker:
    """Étape A : Docker Compose."""

    network = f"{LOAD}_default"
    k6_env = {"BASE_URL": "http://gateway"}

    def __init__(self, setup):
        self.env = {
            "VERSION": VERSION,
            "CORES": str(setup["cores"]),
            "WORKERS": str(setup["workers"]),
        }

    def compose(self, *args, **kwargs):
        return run("docker", "compose", "-f", HERE / "docker-compose.yml", *args, env=self.env, **kwargs)

    def deploy(self):
        Cluster.pause()
        self.compose("up", "-d", "--wait", "--wait-timeout", "240")

    def container(self, name):
        return f"{LOAD}-{name}-1"

    @staticmethod
    def private_key():
        volume = f"{LOAD}_jwt-private:/key:ro"
        image = ("--entrypoint", "cat", "alpine/openssl", "/key/private.pem")
        return run("docker", "run", "--rm", "--network", "none", "-v", volume, *image)

    @staticmethod
    def pause():
        """Arrête les conteneurs, sans rien supprimer."""
        names = run("docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={LOAD}").split()
        if names:
            run("docker", "stop", "-t", "60", *names)  # une base tuée met plus d'une minute à redémarrer


class Cluster:
    """Étapes B et suivantes : Kubernetes."""

    network = "host"  # le réseau de la machine virtuelle : k6 joint directement la gateway

    def __init__(self, setup):
        self.setup = setup
        self.k6_env = {"BASE_URL": f"https://{LOAD}.test"}

    def deploy(self):
        Docker.pause()
        self.prepare_namespace()
        # Nouvel autoscaler à chaque test : il ne garde aucun souvenir du test précédent
        kubectl("delete", "hpa", "--all")
        kubectl("apply", "-f", "-", stdin=self.manifest())
        pods = {"parking-service": self.setup["pods"], "user-service": 2, "notification-service": 2}
        for name, count in pods.items():
            kubectl("scale", f"deployment/{name}", f"--replicas={count}")
        targets = kubectl("get", "statefulset,deployment", "-o", "name").split()
        for target in targets:
            kubectl("rollout", "status", target, "--timeout=180s")
        if self.setup["k8s"] != "fixed":
            self.wait_autoscaler()
        address = run(
            *("kubectl", "-n", "istio-system", "get", "service", "istio-ingressgateway"),
            *("-o", "jsonpath={.spec.clusterIP}"),
        )
        self.k6_env["GATEWAY_IP"] = address

    @staticmethod
    def prepare_namespace():
        setup_cluster.NAMESPACE = LOAD
        setup_cluster.create_secrets()
        run("kubectl", "label", "namespace", LOAD, "istio-injection=enabled", "--overwrite")

    def manifest(self):
        text = run("kubectl", "kustomize", HERE / "k8s" / self.setup["k8s"])
        # Identités et adresses de ce namespace, et un nom de site à part dans la gateway
        text = text.replace("ns/parking-manager/", f"ns/{LOAD}/")
        text = text.replace("*.parking-manager.svc", f"*.{LOAD}.svc")
        text = re.sub(r"(hosts:\n\s*- )['\"]\*['\"]", rf"\g<1>{LOAD}.test", text)
        assert f"{LOAD}.test" in text and "ns/parking-manager" not in text
        return re.sub(r"(image: (?:[a-z0-9]+/)?(?:[a-z-]+-service|frontend)):[\d.]+", rf"\g<1>:{VERSION}", text)

    @staticmethod
    def wait_autoscaler():
        """Un nouvel autoscaler met jusqu'à 2 minutes à lire ses premières mesures."""
        deadline = time.time() + 180
        while time.time() < deadline:
            items = json.loads(kubectl("get", "hpa", "-o", "json"))["items"]
            if items and all(i.get("status", {}).get("currentMetrics") for i in items):
                return
            time.sleep(3)
        raise RuntimeError("l'autoscaler ne reçoit pas de mesures")

    def container(self, name):
        found = run("docker", "ps", "--format", "{{.Names}}", "--filter", f"name=k8s_postgres_{name}-0_{LOAD}_")
        return found.split()[0]

    @staticmethod
    def private_key():
        return setup_cluster.read_secret("jwt-private")["private.pem"]

    @staticmethod
    def pause():
        """Zéro pod pour les services : ils n'utilisent plus le processeur. Les données restent."""
        if kubectl("get", "deployment", "-o", "name", check=False):
            kubectl("delete", "hpa", "--all")
            kubectl("scale", "deployment", "--all", "--replicas=0")


# Exécuté dans l'image de user-service, pour utiliser son propre code
SIGN = """
import json, sys
open("/tmp/private.pem", "w").write(sys.stdin.read())
from src.schemas import User
from src.services import accounts
users, password = int(sys.argv[1]), sys.argv[2]
tokens = [accounts.access_token(User(id=i, name="x", email="x@load.test")) for i in range(1, users + 1)]
print(json.dumps({"password_hash": accounts._hash(password), "tokens": tokens}))
"""


def sign_in_everyone(env):
    """Prépare les jetons de tous les utilisateurs : presque tout le monde arrive déjà connecté.

    Les autres (1 sur 10) donnent leur mot de passe pendant le test. Renvoie l'empreinte du mot de passe.
    """
    settings = {"JWT_PRIVATE_KEY_FILE": "/tmp/private.pem", "ACCESS_TTL": 6 * 3600}
    raw = run(
        *("docker", "run", "--rm", "-i", "--network", "none"),
        *(part for key, value in settings.items() for part in ("-e", f"{key}={value}")),
        *(f"achrafstdioh/user-service:{VERSION}", "python", "-c", SIGN, USERS, PASSWORD),
        stdin=env.private_key(),
    )
    data = json.loads(raw)
    TOKENS.mkdir(exist_ok=True)
    (TOKENS / "tokens.json").write_text(json.dumps(data["tokens"]), encoding="ascii")
    return data["password_hash"]


def sql(env, database, query, **variables):
    container = env.container(database)
    assert LOAD in container  # jamais une autre base que celles des tests
    command = 'psql -q -t -A -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    query = "".join(f"\\set {name} '{text}'\n" for name, text in variables.items()) + query
    return run("docker", "exec", "-i", container, "sh", "-c", command, stdin=query).strip()


def wait_events(env):
    """Attend que tous les événements soient traités : plus rien à envoyer, plus rien qui arrive."""
    previous, deadline = None, time.time() + 180
    while time.time() < deadline:
        current = sql(env, "parking-db", "SELECT count(*) FROM outbox"), sql(
            env, "notification-db", "SELECT count(*) FROM notifications"
        )
        if current == previous and current[0] == "0":
            return
        previous = current
        time.sleep(3)
    raise RuntimeError(f"événements encore en attente (à envoyer, reçus) : {current}")


def reset(env, password_hash):
    wait_events(env)
    for database, query in SEED.items():
        sql(env, database, query, password_hash=password_hash)
    time.sleep(CACHE_TTL)  # les valeurs du test précédent quittent le cache


class Resources(threading.Thread):
    """Mesure régulièrement le processeur, la mémoire et le nombre de conteneurs de chaque service."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.stopped = path, threading.Event()
        self.peak = defaultdict(float)

    @staticmethod
    def service(name):
        if name.startswith(f"{LOAD}-"):
            return re.sub(rf"^{LOAD}-(.+)-\d+$", r"\1", name)
        if name.startswith("k6-"):
            return "k6"
        match = re.match(r"k8s_([a-z0-9-]+)_([a-z0-9-]+)_([a-z0-9-]+)_", name)
        if not match or match[1] == "POD":
            return None
        container, pod, namespace = match.groups()
        if namespace == "istio-system" and "ingressgateway" in pod:
            return "gateway"
        if namespace != LOAD:
            return None
        if container == "postgres":
            return re.sub(r"-\d+$", "", pod)
        return "proxies istio" if container == "istio-proxy" else container

    def run(self):
        start = time.time()
        units = {"KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "B": 0, "kB": 1 / 1024}
        with self.path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["second", "service", "containers", "cpu_cores", "memory_mib"])
            while not self.stopped.is_set():
                line = "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}"
                try:
                    output = run("docker", "stats", "--no-stream", "--format", line, timeout=30)
                except (RuntimeError, subprocess.TimeoutExpired):
                    continue  # un conteneur a disparu pendant la mesure
                second = round(time.time() - start)
                totals = defaultdict(lambda: [0, 0.0, 0.0])
                for row in output.splitlines():
                    name, cpu, memory = row.split("|")
                    service = self.service(name)
                    amount = re.match(r"([\d.]+)([A-Za-z]+)", memory)
                    if service is None or amount is None:
                        continue
                    total = totals[service]
                    total[0] += 1
                    total[1] += float(cpu.rstrip("%") or 0) / 100
                    total[2] += float(amount[1]) * units.get(amount[2], 1)
                for service, (count, cpu, memory) in sorted(totals.items()):
                    writer.writerow([second, service, count, round(cpu, 3), round(memory, 1)])
                    self.peak[service] = max(self.peak[service], count)
                f.flush()
                self.stopped.wait(2)

    def stop(self):
        self.stopped.set()
        self.join(timeout=40)


def k6(env, scenario, run_id, out, smoke):
    out.mkdir(parents=True, exist_ok=True)
    settings = {
        **env.k6_env,
        "RUN_ID": run_id,
        "SMOKE": "1" if smoke else "0",
        "USERS": USERS,
        "PASSWORD": PASSWORD,
        "STADIUM_PARKINGS": STADIUM_PARKINGS,
        "PARKINGS": STADIUM_PARKINGS + OTHER_PARKINGS,
    }
    settings |= {name: os.environ[name] for name in ("PEAK", "HOLD") if os.getenv(name)}
    run(
        *("docker", "run", "--rm", "--name", f"k6-{run_id}", "--network", env.network),
        *("--cpuset-cpus", K6_CPUS, "--user", "0", "-v", f"{HERE / 'k6'}:/scripts:ro", "-v", f"{out}:/out"),
        *("-v", f"{TOKENS}:/tokens:ro"),
        *(part for key, value in settings.items() for part in ("-e", f"{key}={value}")),
        *(K6, "run", "--quiet", "--out", "csv=/out/raw.csv.gz", f"/scripts/{scenario}.js"),
        timeout=900,
    )
    return json.loads((out / "summary.json").read_text(encoding="utf-8"))["metrics"]


def percentile(values, p):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p))]


def measure(folder, name, scenario):
    """Calcule les chiffres d'un test à partir des mesures brutes, et écrit sa « timeline ».

    Les temps de réponse sont ceux des réponses réussies : un pod débordé peut renvoyer des milliers
    d'erreurs en moins d'une milliseconde, qui donneraient l'air d'un service très rapide.
    """
    latencies, failed = defaultdict(list), defaultdict(int)
    with gzip.open(folder / "raw" / name / "raw.csv.gz", "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["metric_name"] == "http_req_duration":
                second = int(row["timestamp"])
                if row["expected_response"] == "true":
                    latencies[second].append(float(row["metric_value"]))
                else:
                    failed[second] += 1
    first, last = min((*latencies, *failed)), max((*latencies, *failed))

    with (folder / f"{name}-timeline.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["second", "ok_per_s", "p50_ms", "p95_ms", "p99_ms", "errors_per_s"])
        for start in range(first, last + 1, SECONDS):
            seconds = range(start, start + SECONDS)
            values = [v for s in seconds for v in latencies[s]]
            shown = [round(percentile(values, p), 1) for p in (0.5, 0.95, 0.99)] if values else [""] * 3
            errors = sum(failed[s] for s in seconds)
            writer.writerow([start - first, len(values) / SECONDS, *shown, errors / SECONDS])

    begin, end = BUSY[scenario]
    end = min(end, last - first)
    busy = range(first + begin, first + end)
    values = [v for s in busy for v in latencies[s]]
    errors = sum(failed[s] for s in busy)
    cpu = defaultdict(list)
    with (folder / f"{name}-resources.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if begin + 5 <= int(row["second"]) <= end:  # docker stats donne la moyenne des secondes d'avant
                cpu[row["service"]].append(float(row["cpu_cores"]))
    cores = {service: statistics.mean(samples) for service, samples in cpu.items()}
    return {
        "ok_per_s": round(len(values) / len(busy), 1),
        "p50_ms": round(percentile(values, 0.5), 1),
        "p95_ms": round(percentile(values, 0.95), 1),
        "p99_ms": round(percentile(values, 0.99), 1),
        "error_percent": round(100 * errors / (len(values) + errors), 2),
        "parking_cpu": round(cores.get("parking-service", 0), 2),
        "parking_db_cpu": round(cores.get("parking-db", 0), 2),
        "user_cpu": round(cores.get("user-service", 0), 2),
        "istio_cpu": round(cores.get("proxies istio", 0) + cores.get("gateway", 0), 2),
        "k6_cpu": round(cores.get("k6", 0), 2),
    }


def check_reservations(env, scenario, metrics):
    """Compare ce que k6 a vu, la base des réservations et les notifications."""
    wait_events(env)

    def count(name):
        return int(value(metrics, name, "count"))

    made, cancelled = count("reservations_made"), count("reservations_cancelled")
    parking = sql(
        env,
        "parking-db",
        """SELECT (SELECT count(*) FROM reservations),
                  (SELECT count(*) FROM spots WHERE status = 'reserved'),
                  (SELECT count(*) FROM (SELECT spot_id FROM reservations GROUP BY spot_id HAVING count(*) > 1) d),
                  (SELECT count(*) FROM (SELECT p.id FROM parkings p JOIN reservations r ON r.parking_id = p.id
                                         GROUP BY p.id HAVING count(*) > p.car_spots) o)""",
    )
    rows, reserved, doubles, overbooked = map(int, parking.split("|"))
    events = int(sql(env, "notification-db", CREATED))
    if scenario == "stadium":
        # Personne n'annule : deux confirmations pour une même place seraient une double réservation,
        # même si la base l'avait oubliée
        distinct = int(sql(env, "notification-db", CREATED.replace("count(*)", "count(DISTINCT data->>'spot_id')")))
        doubles = max(doubles, events - distinct)
    # Avec des erreurs, une réservation peut avoir abouti sans que l'utilisateur ait reçu la réponse
    errors = value(metrics, "request_errors", "rate") or value(metrics, "request_errors", "value")
    problems = []
    if doubles or overbooked or rows != reserved:
        problems.append(f"{doubles} double(s), {overbooked} parking(s) trop plein(s), {rows} réservations pour {reserved} places")
    if events < made or (events > made and not errors) or (scenario == "stadium" and events != rows):
        problems.append(f"{events} notifications, {made} réservations confirmées, {rows} en base")
    if rows < made - cancelled:
        problems.append(f"{made} confirmées, {cancelled} annulées, mais {rows} en base")
    return made, count("reservations_refused"), doubles + overbooked, " ; ".join(problems)


COLUMNS = (
    "date setup scenario repeat version status requests ok_per_s p50_ms p95_ms p99_ms error_percent "
    "reservations_made reservations_refused double_reservations dropped_iterations "
    "parking_pods_max parking_cpu parking_db_cpu user_cpu istio_cpu k6_cpu note"
).split()


def value(metrics, name, key):
    """k6 range les valeurs directement dans la mesure ou dans « values », selon sa version."""
    metric = metrics.get(name, {})
    return metric.get("values", metric).get(key, 0) or 0


def one_run(setup_name, scenario, repeat, folder, smoke):
    setup = SETUPS[setup_name]
    name = f"{setup_name}-{scenario}-{repeat}"
    env = Cluster(setup) if "k8s" in setup else Docker(setup)
    env.deploy()
    password_hash = sign_in_everyone(env)
    reset(env, password_hash)
    if not smoke:
        # Échauffement, non mesuré : connexions ouvertes, code chargé
        k6(env, "normal", f"warm-{name}".lower(), folder / "raw" / name / "warmup", smoke=True)
        reset(env, password_hash)

    raw = folder / "raw" / name
    resources = Resources(folder / f"{name}-resources.csv")
    resources.start()
    try:
        metrics = k6(env, scenario, f"{name}-{int(time.time())}".lower(), raw, smoke)
    finally:
        resources.stop()
    made, refused, doubles, problems = check_reservations(env, scenario, metrics)

    return {
        "version": VERSION,
        "status": "problem" if problems else "ok",
        "requests": int(value(metrics, "http_reqs", "count")),
        **measure(folder, name, scenario),
        "reservations_made": made,
        "reservations_refused": refused,
        "double_reservations": doubles,
        "dropped_iterations": int(value(metrics, "dropped_iterations", "count")),
        "parking_pods_max": int(resources.peak["parking-service"]),
        "note": problems,
    }


def read_runs(path):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def recompute(folder):
    """Refait les chiffres de tous les tests à partir des mesures brutes, gardées dans raw/."""
    rows = read_runs(folder / "runs.csv")
    for row in rows:
        if row["status"] != "failed":
            row |= measure(folder, f"{row['setup']}-{row['scenario']}-{row['repeat']}", row["scenario"])
    with (folder / "runs.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_summary(folder, smoke):
    """Médiane des répétitions, pour chaque montage et chaque scénario."""
    groups = defaultdict(list)
    for row in read_runs(folder / "runs.csv"):
        if row["status"] != "failed":
            groups[row["scenario"], row["setup"]].append(row)
    shown = {
        "Successful requests/s": "ok_per_s",
        "p50 (ms)": "p50_ms",
        "p95 (ms)": "p95_ms",
        "p99 (ms)": "p99_ms",
        "Errors (%)": "error_percent",
        "Reservations": "reservations_made",
        "People not served": "dropped_iterations",
        "Pods (max)": "parking_pods_max",
        "CPU parking-service": "parking_cpu",
        "CPU parking-db": "parking_db_cpu",
        "CPU Istio": "istio_cpu",
    }
    lines = [f"# Load tests: {folder.name}", "", "Median of the runs. Response times are those of successful requests."]
    lines += ["Rates, times, errors and CPU (average, in cores) are measured during the busy part of the test:"]
    lines += ["the 2 minutes of the spike for `stadium`, the whole test for `normal`. The other columns cover the whole test."]
    if smoke:
        lines += ["", "**Smoke test: these numbers only show that everything works. Never use them in the report.**"]
    for scenario in SCENARIOS:
        rows = [(setup, groups[scenario, setup]) for setup in SETUPS if groups.get((scenario, setup))]
        if not rows:
            continue
        lines += ["", f"## {scenario}", "", f"| Setup | Runs | {' | '.join(shown)} | Double reservations |"]
        lines.append("|---" * (len(shown) + 3) + "|")
        for setup, runs in rows:
            medians = (f"{statistics.median(float(r[c]) for r in runs):.4g}" for c in shown.values())
            doubles = sum(int(r["double_reservations"]) for r in runs)
            lines.append(f"| {setup} | {len(runs)} | {' | '.join(medians)} | {doubles} |")
    (folder / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Tests de charge")
    parser.add_argument("--session", default=f"{datetime.now():%Y-%m-%d-%Hh%M}")
    parser.add_argument("--setups", nargs="+", default=list(SETUPS), choices=list(SETUPS))
    parser.add_argument("--scenarios", nargs="+", default=list(SCENARIOS), choices=SCENARIOS)
    parser.add_argument("--repeats", type=int)
    parser.add_argument("--recompute", action="store_true", help="refaire les chiffres à partir des mesures brutes")
    parser.add_argument("--smoke", action="store_true", help="essais très courts, résultats à part")
    args = parser.parse_args()
    repeats = args.repeats or (1 if args.smoke else 3)
    folder = HERE / "results" / ("smoke" if args.smoke else "") / args.session
    folder.mkdir(parents=True, exist_ok=True)
    runs = folder / "runs.csv"
    if args.recompute:
        recompute(folder)
        write_summary(folder, args.smoke)
        return
    done = {(r["setup"], r["scenario"], r["repeat"]) for r in read_runs(runs) if r["status"] != "failed"}

    # Une répétition complète de tous les montages, puis la suivante : si la machine ralentit
    # au cours de la nuit, tous les montages sont touchés de la même façon
    plan = [
        (setup, scenario, repeat)
        for repeat in range(1, repeats + 1)
        for setup in args.setups
        for scenario in args.scenarios
        if (setup, scenario, str(repeat)) not in done
    ]
    log(f"{len(plan)} test(s) à faire, résultats dans {folder}")
    failures = 0
    try:
        for number, (setup, scenario, repeat) in enumerate(plan, start=1):
            log(f"[{number}/{len(plan)}] {setup} {scenario} n°{repeat}")
            row = {"date": f"{datetime.now():%Y-%m-%d %H:%M}", "setup": setup, "scenario": scenario, "repeat": repeat}
            try:
                row |= one_run(setup, scenario, repeat, folder, args.smoke)
            except Exception as error:  # un échec est noté, et la nuit continue
                row |= {"version": VERSION, "status": "failed", "note": str(error)[:500]}
            failures += row["status"] != "ok"
            new = not runs.exists()
            with runs.open("a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, COLUMNS)
                if new:
                    writer.writeheader()
                writer.writerow(row)
            write_summary(folder, args.smoke)
            shown = ("status", "ok_per_s", "p95_ms", "error_percent", "reservations_made", "double_reservations", "note")
            log("    " + ", ".join(f"{k}={row[k]}" for k in shown if row.get(k) not in (None, "")))
    finally:
        Docker.pause()
        Cluster.pause()
    log(f"Terminé, {failures} test(s) avec un problème. Résumé : {folder / 'summary.md'}")
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
