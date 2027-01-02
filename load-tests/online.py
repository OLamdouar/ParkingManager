"""Envoie un pic de lectures au site en ligne et dessine la réaction de Kubernetes (environ 3 minutes).

    python -X utf8 load-tests/online.py
    python -X utf8 load-tests/online.py --rate 150 --hold 60s

Il faut Docker, matplotlib, et kubectl connecté au cluster Google. Seulement des lectures : rien n'est créé.
À n'utiliser que sur ce site : envoyer autant de demandes à un site qui n'est pas à soi est une attaque.
Pendant le test, la console Google montre les mêmes mesures : Kubernetes Engine > Workloads > parking-service.
"""
import argparse
import csv
import json
import subprocess
import sys
import threading
import time
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

from charts import GRID, IMAGES, INK, MUTED, plt

HERE = Path(__file__).resolve().parent
URL = "https://parkingmanager.duckdns.org"
K6 = "grafana/k6:2.4.0"
BLUE = "#257de0"


def kubectl(*args):
    return subprocess.run(["kubectl", "-n", "parking-manager", *args], capture_output=True, text=True, check=True).stdout


def watch(samples, stop):
    """Processeur et pods prêts de parking-service, toutes les 3 secondes."""
    while not stop.wait(3):
        try:
            hpa, deployment = json.loads(kubectl("get", "hpa/parking-service", "deployment/parking-service", "-o", "json"))["items"]
            metric = hpa["status"]["currentMetrics"][0]["containerResource"]["current"]["averageUtilization"]
            samples.append((time.time(), metric, deployment["status"].get("readyReplicas", 0)))
        except (subprocess.CalledProcessError, KeyError, IndexError) as error:
            print(f"  mesure manquée : {error}", flush=True)


def draw(seconds, samples, start, target):
    figure, (top, middle, bottom) = plt.subplots(3, 1, figsize=(8, 6.2), sharex=True, height_ratios=(1, 1, 0.8))
    last = max(seconds)
    top.plot(range(last), [seconds[s] for s in range(last)], color=BLUE, linewidth=2)
    top.set_title("Requests per second")
    times = [t - start for t, _, _ in samples]
    middle.plot(times, [cpu for _, cpu, _ in samples], color=BLUE, linewidth=2)
    middle.axhline(target, color=MUTED, linewidth=1, linestyle=(0, (4, 3)))
    middle.annotate(f"Pods are added above {target}%", (0, target), xytext=(0, 4), textcoords="offset points", color=MUTED)
    middle.set_title("Processor use, in % of what the pods asked for")
    pods = [count for _, _, count in samples]
    bottom.step(times, pods, where="post", color=BLUE, linewidth=2)
    bottom.set_title("parking-service pods ready")
    bottom.set_yticks(range(0, max(pods) + 2, 2))
    bottom.set_xlabel("Seconds since the start")
    peak = pods.index(max(pods))
    bottom.annotate(f"{max(pods)} pods", (times[peak], max(pods)), xytext=(0, 5), textcoords="offset points", color=INK)
    for axis in (top, middle, bottom):
        axis.set_ylim(bottom=0)
        axis.margins(x=0, y=0.2)
        axis.grid(axis="y", color=GRID)
    figure.tight_layout()
    figure.savefig(IMAGES / "online-spike.png")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rate", type=int, default=250, help="demandes par seconde pendant le pic")
    parser.add_argument("--hold", default="120s", help="durée du pic")
    options = parser.parse_args()
    if not kubectl("config", "current-context").startswith("gke_"):
        sys.exit("kubectl n'est pas connecté au cluster Google")
    target = json.loads(kubectl("get", "hpa/parking-service", "-o", "json"))["spec"]["metrics"][0]
    target = target["containerResource"]["target"]["averageUtilization"]
    with urllib.request.urlopen(f"{URL}/api/parkings", timeout=10) as reply:
        ids = [parking["id"] for parking in json.load(reply)]

    out = HERE / "results" / "online" / datetime.now().strftime("%Y-%m-%d-%Hh%M")
    (out / "raw").mkdir(parents=True)
    samples, stop = [], threading.Event()
    watcher = threading.Thread(target=watch, args=(samples, stop))
    watcher.start()
    start = time.time()
    try:
        k6 = subprocess.run(
            [
                *("docker", "run", "--rm", "-v", f"{HERE / 'k6'}:/k6:ro", "-v", f"{out / 'raw'}:/out"),
                *("-e", f"BASE_URL={URL}", "-e", f"RATE={options.rate}", "-e", f"HOLD={options.hold}"),
                *("-e", f"PARKINGS={json.dumps(ids)}", K6, "run", "--quiet", "--out", "csv=/out/k6.csv", "/k6/online.js"),
            ]
        )
    finally:
        stop.set()
        watcher.join()

    seconds, durations, failed = Counter(), [], 0
    with (out / "raw" / "k6.csv").open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["metric_name"] == "http_req_duration":
                seconds[int(float(row["timestamp"]) - start)] += 1
                durations.append(float(row["metric_value"]))
                failed += row["status"] != "200"
    durations.sort()
    with (out / "pods.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["second", "cpu_percent", "pods_ready"])
        writer.writerows((round(t - start), cpu, pods) for t, cpu, pods in samples)
    summary = {
        "requests": len(durations),
        "failed": failed,
        "peak_requests_per_second": max(seconds.values()),
        "median_ms": round(durations[len(durations) // 2]),
        "p95_ms": round(durations[int(len(durations) * 0.95)]),
        "pods_before": samples[0][2],
        "pods_max": max(s[2] for s in samples),
        "cpu_max_percent": max(s[1] for s in samples),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    draw(seconds, samples, start, target)
    print(json.dumps(summary, indent=2))
    sys.exit(k6.returncode)


if __name__ == "__main__":
    main()
