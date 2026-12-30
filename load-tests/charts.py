"""Dessine les graphiques du rapport à partir des résultats (il faut matplotlib : pip install matplotlib).

    python -X utf8 load-tests/charts.py nuit-1
"""
import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
IMAGES = HERE.parent / "docs" / "images"
SETUPS = ("A1", "A2", "A3", "B1", "B2", "B4", "C", "D")
LABELS = {
    "A1": "A1\n1 core",
    "A2": "A2\n2 cores",
    "A3": "A3\n3 cores",
    "B1": "B1\n1 pod",
    "B2": "B2\n2 pods",
    "B4": "B4\n4 pods",
    "C": "C\nautoscaling",
    "D": "D\n+ cache",
}
# Une couleur par montage, la même dans toutes les courbes (ordre validé pour les daltoniens)
COLORS = {"B2": "#257de0", "B4": "#f47230", "C": "#00b894", "D": "#f2a600"}
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"

plt.rcParams.update(
    {
        "font.family": ["Segoe UI", "DejaVu Sans"],
        "font.size": 10,
        "text.color": INK,
        "axes.edgecolor": GRID,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.titlesize": 11,
        "axes.titleweight": "semibold",
        "axes.titlelocation": "left",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.axisbelow": True,
        "ytick.left": False,
        "savefig.dpi": 160,
        "figure.facecolor": "white",
    }
)


def read(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def compare(runs, scenario, column, title, axis, digits=0):
    """Une colonne par montage : la médiane, et un point par répétition."""
    values = defaultdict(list)
    for run in runs:
        if run["scenario"] == scenario and run["status"] != "failed":
            values[run["setup"]].append(float(run[column]))
    shown = [setup for setup in SETUPS if values[setup]]
    top = max(v for setup in shown for v in values[setup])
    for x, setup in enumerate(shown):
        median = statistics.median(values[setup])
        axis.bar(x, median, width=0.5, color="#257de0", linewidth=0)
        if len(values[setup]) > 1:
            axis.scatter([x] * len(values[setup]), values[setup], s=16, color=INK, edgecolor="white", linewidth=0.8, zorder=3)
        axis.text(x, max(values[setup]) + top * 0.03, f"{median:,.{digits}f}", ha="center", va="bottom", color=INK)
    axis.set_xticks(range(len(shown)), [LABELS[setup] for setup in shown])
    axis.set_ylim(0, top * 1.15)
    axis.set_title(title, pad=10)
    axis.grid(axis="y", color=GRID, linewidth=0.8)
    axis.tick_params(axis="x", length=0)


def series(folder, setup, scenario, suffix, column, keep=lambda row: True):
    """Médiane des répétitions, par tranche de 5 secondes."""
    points = defaultdict(list)
    for path in sorted(folder.glob(f"{setup}-{scenario}-*-{suffix}.csv")):
        for row in read(path):
            if keep(row) and row[column] != "":
                points[int(row["second"]) // 5 * 5].append(float(row[column]))
    seconds = sorted(points)
    return seconds, [statistics.median(points[s]) for s in seconds]


def over_time(folder, setups, path):
    panels = (
        ("Successful requests per second", "timeline", "ok_per_s", lambda row: True, 1),
        ("Response time, 95th percentile of successful requests (seconds)", "timeline", "p95_ms", lambda row: True, 1000),
        ("Pods of parking-service", "resources", "containers", lambda row: row["service"] == "parking-service", 1),
    )
    figure, axes = plt.subplots(3, 1, figsize=(9, 8.4), sharex=True, height_ratios=(3, 3, 2))
    for axis, (title, suffix, column, keep, unit) in zip(axes, panels):
        axis.axvspan(40, 160, color="#f4f4f4", linewidth=0)
        for setup in setups:
            seconds, values = series(folder, setup, "stadium", suffix, column, keep)
            style = {"drawstyle": "steps-post"} if suffix == "resources" else {}
            axis.plot(seconds, [v / unit for v in values], color=COLORS[setup], linewidth=2, label=LABELS[setup].replace("\n", ": "), **style)
        axis.set_title(title, pad=8)
        axis.set_ylim(bottom=0)
        axis.grid(axis="y", color=GRID, linewidth=0.8)
    axes[0].text(42, axes[0].get_ylim()[1] * 0.97, "spike: 40 new people per second", color=MUTED, va="top", fontsize=9)
    axes[2].set_xlabel("Seconds since the start of the test")
    axes[2].set_xlim(0, 240)
    axes[2].yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="upper left", ncols=len(setups), frameon=False, bbox_to_anchor=(0.05, 1.0))
    figure.tight_layout(rect=(0, 0, 1, 0.96))
    figure.savefig(path)


def main():
    folder = HERE / "results" / sys.argv[1]
    runs = read(folder / "runs.csv")
    IMAGES.mkdir(parents=True, exist_ok=True)

    figure, axes = plt.subplots(2, 1, figsize=(9, 6.6))
    compare(runs, "stadium", "ok_per_s", "Successful requests per second during the spike", axes[0])
    compare(runs, "stadium", "error_percent", "Requests that failed during the spike (%)", axes[1], digits=1)
    figure.tight_layout(h_pad=2.5)
    figure.savefig(IMAGES / "load-setups.png")

    over_time(folder, [s for s in COLORS if any(r["setup"] == s for r in runs)], IMAGES / "load-timeline.png")


if __name__ == "__main__":
    main()
