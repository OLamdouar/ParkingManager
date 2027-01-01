"""Prépare le cluster Kubernetes avant `kubectl apply -k k8s`. Peut être relancé sans risque.

    python scripts/setup_cluster.py
    python scripts/setup_cluster.py --phone     # certificat HTTPS accepté par un téléphone du réseau local
    python scripts/setup_cluster.py --gke --ip 35.187.4.248 --domain parkingmanager.duckdns.org

  1. installe Istio (gateway HTTPS, mTLS), l'application des NetworkPolicy et les mesures pour l'autoscaling ;
  2. crée un mot de passe aléatoire pour chaque base et pour Redis : aucun n'est dans Git ;
  3. crée les clés des jetons de connexion et le compte administrateur ;
  4. crée un certificat HTTPS auto-signé pour localhost.

Avec --gke, pour le cluster créé par terraform/ : GKE mesure déjà les pods et applique les NetworkPolicy.
La gateway prend l'adresse IP fixe, et Let's Encrypt fournit un certificat reconnu pour le domaine.

Il faut kubectl et Docker. Rien n'est supprimé, et un secret existant est gardé. Seule exception :
l'ancien mot de passe de développement « dev » (versions 2.4 et avant) est remplacé, dans la base aussi.
"""
import argparse
import base64
import json
import secrets
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADDONS = ROOT / "k8s" / "addons"
PHONE_CA = ROOT / "phone-ca.crt"  # ignoré par Git
NAMESPACE = "parking-manager"  # load-tests/run.py le remplace par celui des tests
ISTIO_VERSION = "1.32.2"
CERT_MANAGER_VERSION = "v1.22.0"
DATABASES = {  # secret -> utilisateur et nom de la base
    "user-db": ("user_service", "users"),
    "parking-db": ("parking_service", "parkings"),
    "notification-db": ("notification_service", "notifications"),
}


def run(*args, stdin=None, check=True):
    result = subprocess.run(args, input=stdin, capture_output=True, text=True, encoding="utf-8")
    if check and result.returncode:
        sys.exit(f"Échec de {' '.join(args[:4])}... :\n{result.stderr}")
    return result.stdout if result.returncode == 0 else None


def kubectl(*args, **kwargs):
    return run("kubectl", *args, **kwargs)


def ensure_namespace(name):
    if kubectl("get", "namespace", name, check=False) is None:
        kubectl("create", "namespace", name)


def write_secret(name, data, namespace=None, kind="Opaque", action="create"):
    """Le contenu passe par l'entrée standard : il n'apparaît pas dans la liste des processus."""
    body = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name, "namespace": namespace or NAMESPACE},
        "type": kind,
        "stringData": data,
    }
    kubectl(action, "-f", "-", stdin=json.dumps(body))


def read_secret(name, namespace=None):
    raw = kubectl("-n", namespace or NAMESPACE, "get", "secret", name, "-o", "json", check=False)
    if raw is None:
        return None
    data = json.loads(raw).get("data", {})
    return {key: base64.b64decode(value).decode() for key, value in data.items()}


def install_addons(gke_ip=None):
    ensure_namespace("istio-system")
    print(f"Istio {ISTIO_VERSION} : installation...", flush=True)
    options = []
    if gke_ip:
        gateway = "values.gateways.istio-ingressgateway"
        # Local : la gateway voit la vraie adresse IP des visiteurs
        options = ["--set", f"{gateway}.loadBalancerIP={gke_ip}"]
        options += ["--set", f"{gateway}.externalTrafficPolicy=Local"]
    manifest = run(
        *("docker", "run", "--rm", "-i", f"istio/istioctl:{ISTIO_VERSION}"),
        *("manifest", "generate", "-f", "-", *options),
        stdin=(ADDONS / "istio.yaml").read_text(encoding="utf-8"),
    )
    kubectl("apply", "--server-side", "--force-conflicts", "-f", "-", stdin=manifest)
    targets = [("istio-system", "deployment/istiod"), ("istio-system", "deployment/istio-ingressgateway")]
    if not gke_ip:
        kubectl("apply", "-f", str(ADDONS / "network-policies.yaml"))
        kubectl("apply", "-f", str(ADDONS / "metrics-server.yaml"))
        targets += [("kube-system", "daemonset/kube-network-policies"), ("kube-system", "deployment/metrics-server")]
    for namespace, target in targets:
        kubectl("-n", namespace, "rollout", "status", target, "--timeout=180s")
        print(f"  {target} prêt", flush=True)


def replace_dev_password(name, user, database, password):
    """Change le mot de passe dans la base (ses données sont gardées), puis dans le secret."""
    pod = f"{name}-password"
    write_secret(pod, {"NEW": password})
    command = """echo "ALTER ROLE :\\"user\\" PASSWORD :'new'" | psql -v ON_ERROR_STOP=1 -v user="$PGUSER" -v new="$NEW" """
    body = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": pod,
            "namespace": NAMESPACE,
            "annotations": {"sidecar.istio.io/inject": "false"},
        },
        "spec": {
            "restartPolicy": "Never",
            "containers": [
                {
                    "name": "psql",
                    "image": "postgres:17-alpine",
                    "command": ["sh", "-c", command],
                    "env": [
                        {"name": "PGHOST", "value": name},
                        {"name": "PGUSER", "value": user},
                        {"name": "PGDATABASE", "value": database},
                        {"name": "PGPASSWORD", "value": "dev"},
                        {"name": "NEW", "valueFrom": {"secretKeyRef": {"name": pod, "key": "NEW"}}},
                    ],
                }
            ],
        },
    }
    kubectl("create", "-f", "-", stdin=json.dumps(body))
    phase = "--for=jsonpath={.status.phase}=Succeeded"
    done = kubectl("-n", NAMESPACE, "wait", phase, f"pod/{pod}", "--timeout=60s", check=False)
    if done is None:
        logs = kubectl("-n", NAMESPACE, "logs", pod, check=False)
        kubectl("-n", NAMESPACE, "delete", "pod,secret", pod)
        sys.exit(f"{name} : mot de passe non changé, l'ancien reste valable.\n{logs}")
    write_secret(name, db_secret(user, database, password), action="replace")
    kubectl("-n", NAMESPACE, "delete", "pod,secret", pod)


def db_secret(user, database, password):
    return {"POSTGRES_USER": user, "POSTGRES_PASSWORD": password, "POSTGRES_DB": database}


def create_secrets():
    ensure_namespace(NAMESPACE)
    for name, (user, database) in DATABASES.items():
        current = read_secret(name)
        password = secrets.token_hex(24)
        if current is None:
            write_secret(name, db_secret(user, database, password))
            print(f"  {name} : mot de passe créé")
        elif current["POSTGRES_PASSWORD"] == "dev":
            replace_dev_password(name, user, database, password)
            print(f"  {name} : mot de passe de développement remplacé")
        else:
            print(f"  {name} : déjà là")
    if read_secret("redis") is None:
        write_secret("redis", {"REDIS_PASSWORD": secrets.token_hex(24)})
        print("  redis : mot de passe créé")
    create_login_keys()
    if read_secret("admin-account") is None:
        account = {"ADMIN_EMAIL": "admin@example.com", "ADMIN_PASSWORD": secrets.token_urlsafe(18)}
        write_secret("admin-account", account)
        print("  compte administrateur créé : son mot de passe est dans le secret admin-account")


def create_login_keys():
    """Clé privée : seul user-service la lit. Clé publique : donnée aux trois services."""
    private = read_secret("jwt-private")
    if private is None:
        openssl = ("docker", "run", "--rm", "-i", "alpine/openssl")
        private = {"private.pem": run(*openssl, "genpkey", "-algorithm", "ed25519")}
        write_secret("jwt-private", private)
        print("  clés de connexion créées")
    if read_secret("jwt-public") is None:
        openssl = ("docker", "run", "--rm", "-i", "alpine/openssl")
        public = run(*openssl, "pkey", "-pubout", stdin=private["private.pem"])
        write_secret("jwt-public", {"public.pem": public})


def create_certificate():
    if read_secret("parking-manager-tls", "istio-system") is not None:
        print("  certificat HTTPS : déjà là")
        return
    pem = run(
        *("docker", "run", "--rm", "alpine/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes"),
        *("-days", "365", "-subj", "/CN=localhost"),
        *("-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"),
        *("-keyout", "/dev/stdout", "-out", "/dev/stdout"),
    )
    split = pem.index("-----BEGIN CERTIFICATE-----")
    data = {"tls.key": pem[pem.index("-----BEGIN") : split], "tls.crt": pem[split:]}
    write_secret("parking-manager-tls", data, "istio-system", "kubernetes.io/tls")
    print("  certificat HTTPS créé pour localhost")


def create_phone_certificate():
    """Certificat signé par une autorité créée pour l'occasion, à installer sur le téléphone.

    Un téléphone refuse d'installer l'application si le certificat n'est pas reconnu. La clé de
    l'autorité est détruite aussitôt : personne ne pourra signer un autre certificat avec.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))  # n'envoie rien : donne l'adresse de cette machine sur le réseau
        address = s.getsockname()[0]
    name = f"{socket.gethostname().lower()}.local"
    names = f"DNS:localhost,DNS:{name},IP:127.0.0.1,IP:{address}"
    script = """
        cd /tmp
        openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=ParkingManager (test)" \\
            -addext basicConstraints=critical,CA:TRUE,pathlen:0 -addext keyUsage=critical,keyCertSign \\
            -keyout ca.key -out ca.crt 2>/dev/null
        openssl req -newkey rsa:2048 -nodes -subj /CN=ParkingManager -keyout tls.key -out tls.csr 2>/dev/null
        printf "subjectAltName=$NAMES\\nextendedKeyUsage=serverAuth\\nbasicConstraints=CA:FALSE\\n" > ext
        openssl x509 -req -in tls.csr -CA ca.crt -CAkey ca.key -days 365 -extfile ext -out tls.crt 2>/dev/null
        cat tls.key; echo =====; cat tls.crt; echo =====; cat ca.crt
    """
    out = run(
        *("docker", "run", "--rm", "--network", "none", "--entrypoint", "sh", "-e", f"NAMES={names}"),
        *("alpine/openssl", "-ec", script),
    )
    key, certificate, authority = out.split("=====\n")
    exists = read_secret("parking-manager-tls", "istio-system") is not None
    write_secret(
        "parking-manager-tls",
        {"tls.key": key, "tls.crt": certificate},
        "istio-system",
        "kubernetes.io/tls",
        action="replace" if exists else "create",
    )
    PHONE_CA.write_text(authority, encoding="ascii", newline="\n")
    print(f"  certificat HTTPS créé pour https://{name} et https://{address}")
    print(f"  à installer sur le téléphone (certificat d'autorité) : {PHONE_CA}")


def request_certificate(domain):
    """Demande le certificat à Let's Encrypt. Il arrive quand le domaine mène à la gateway."""
    print(f"cert-manager {CERT_MANAGER_VERSION} : installation...", flush=True)
    release = "https://github.com/cert-manager/cert-manager/releases/download"
    kubectl("apply", "--server-side", "-f", f"{release}/{CERT_MANAGER_VERSION}/cert-manager.yaml")
    for name in ("cert-manager", "cert-manager-cainjector", "cert-manager-webhook"):
        kubectl("-n", "cert-manager", "rollout", "status", f"deployment/{name}", "--timeout=180s")
    body = (ADDONS / "certificate.yaml").read_text(encoding="utf-8").replace("[DOMAIN]", f"[{domain}]")
    kubectl("apply", "-f", "-", stdin=body)
    print(f"  certificat demandé pour {domain}")


def parse_arguments():
    parser = argparse.ArgumentParser(description="Prépare le cluster Kubernetes")
    parser.add_argument("--phone", action="store_true", help="certificat pour un téléphone du réseau local")
    parser.add_argument("--gke", action="store_true", help="cluster Google créé par terraform/")
    parser.add_argument("--ip", help="avec --gke : adresse fixe (terraform output gateway_ip)")
    parser.add_argument("--domain", help="avec --gke : nom de domaine qui mène à cette adresse")
    options = parser.parse_args()
    if options.gke and (options.phone or not (options.ip and options.domain)):
        parser.error("--gke demande --ip et --domain, sans --phone")
    return options


if __name__ == "__main__":
    options = parse_arguments()
    cluster = run("kubectl", "config", "current-context").strip()
    print(f"Cluster : {cluster}")
    # kubectl garde le dernier cluster utilisé : ne pas préparer l'un avec les réglages de l'autre
    if cluster.startswith("gke_") != options.gke:
        sys.exit("Ce cluster ne correspond pas à l'option --gke. Changer avec : kubectl config use-context NOM")
    if options.phone:
        create_phone_certificate()
        sys.exit()
    install_addons(options.ip)
    print("Secrets")
    create_secrets()
    create_certificate()
    if options.gke:
        request_certificate(options.domain)
    print("Prêt : kubectl apply -k k8s")
