"""Met à jour les quatre services du cluster, et revient à la version précédente en cas d'échec.

    python scripts/deploy.py 3.1.0 https://parkingmanager.duckdns.org

Lancé par GitHub Actions pour chaque tag de version. Les pods sont remplacés un par un : le site
reste ouvert. La mise à jour est réussie si tous les pods sont prêts et si le site répond.
"""
import subprocess
import sys
import time
import urllib.request

REGISTRY = "europe-west1-docker.pkg.dev/parkingmanager-mlsd-2027/parking-manager"
SERVICES = ["user-service", "parking-service", "notification-service", "frontend"]
ROLLOUT_TIMEOUT = 180  # secondes, pour tous les services


def kubectl(*args):
    return subprocess.run(
        ["kubectl", "-n", "parking-manager", *args], capture_output=True, text=True, encoding="utf-8"
    )


def current_image(service):
    path = f"jsonpath={{.spec.template.spec.containers[?(@.name=='{service}')].image}}"
    result = kubectl("get", "deployment", service, "-o", path)
    if result.returncode or not result.stdout:
        sys.exit(f"{service} : version actuelle illisible. {result.stderr}")
    return result.stdout.strip()


def update(images):
    """Change les images, puis attend que tous les nouveaux pods soient prêts."""
    for service, image in images.items():
        result = kubectl("set", "image", f"deployment/{service}", f"{service}={image}")
        if result.returncode:
            print(f"  {service} : {result.stderr.strip()}", flush=True)
            return False
    deadline = time.time() + ROLLOUT_TIMEOUT
    for service in images:
        left = max(1, int(deadline - time.time()))
        result = kubectl("rollout", "status", f"deployment/{service}", f"--timeout={left}s")
        if result.returncode:
            print(f"  {service} : pas prêt. {result.stderr.strip()}", flush=True)
            return False
        print(f"  {service} : prêt", flush=True)
    return True


def site_answers(url):
    """Une page et une lecture en base, avec quelques essais : la gateway découvre les nouveaux pods."""
    for path in ("/", "/api/parkings"):
        for _ in range(10):
            try:
                with urllib.request.urlopen(url + path, timeout=10) as response:
                    if response.status == 200:
                        break
            except OSError as error:
                print(f"  {path} : {error}", flush=True)
            time.sleep(3)
        else:
            return False
    return True


def main():
    version, url = sys.argv[1], sys.argv[2].rstrip("/")
    before = {service: current_image(service) for service in SERVICES}
    print(f"Mise à jour vers {version}", flush=True)
    if update({service: f"{REGISTRY}/{service}:{version}" for service in SERVICES}) and site_answers(url):
        print(f"Version {version} en ligne : {url}")
        return
    print("Échec : retour à la version précédente", flush=True)
    restored = update(before) and site_answers(url)
    sys.exit("Version précédente rétablie" if restored else "Version précédente NON rétablie : à vérifier à la main")


if __name__ == "__main__":
    main()
