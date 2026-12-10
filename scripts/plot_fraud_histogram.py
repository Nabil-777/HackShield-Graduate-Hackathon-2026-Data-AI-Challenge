"""Fraud score distribution on the frozen hidden test (N=300), genuine vs fraudulent, with the 0.55 threshold.

Usage:
    python scripts/plot_fraud_histogram.py

Writes results/eval/plots/fraud_score_histogram.png and results/eval/fraud_score_distribution.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import MultipleLocator

# Importing run_eval also pins the heuristic vision backend, as in the official evaluation.
from scripts.run_eval import (
    BENCH_DIR,
    EVAL_OUT_DIR,
    EXTENDED_CONTRACT_PATH,
    _evaluate_split,
    generate_benchmark,
    parse_contract_markdown,
)

THRESHOLD = 0.55
# Rounded so that 0.55 is exactly a bin edge: a bar never straddles the threshold.
BIN_EDGES = np.round(np.linspace(0.0, 1.0, 21), 2)

GENUINE_COLOR = "#2a78d6"  # blue / orange: colorblind-safe pair
FRAUD_COLOR = "#eb6834"
INK = "#1a1a19"
MUTED = "#5f5e5a"
GRID = "#e4e3df"


def collect_distribution() -> dict[str, Any]:
    """Score every hidden-test case with the shipped Noisy-OR pipeline and summarise by ground truth."""
    ds_file = BENCH_DIR / "vericlaim_400.json"
    ds = json.loads(ds_file.read_text(encoding="utf-8")) if ds_file.exists() else generate_benchmark()
    hidden = [r for r in ds["records"] if r["split"] == "hidden_test"]

    metrics = _evaluate_split(
        hidden,
        BENCH_DIR,
        BENCH_DIR / "policies.json",
        parse_contract_markdown(EXTENDED_CONTRACT_PATH),
        anchor=ds["anchor"],
        scorer_mode="noisy_or",
    )
    y_true = np.asarray(metrics["_raw_curves"]["y_true_fraud"])
    scores = np.asarray(metrics["_raw_curves"]["y_score_fraud"], dtype=float)
    genuine, fraud = scores[y_true == 0], scores[y_true == 1]

    # The route can also be set by hard rules, so it is reported separately from the pure score cut.
    route_labels = metrics["route_confusion_matrix"]["labels"]
    n_routed = sum(row[route_labels.index("fraud_review")] for row in metrics["route_confusion_matrix"]["matrix"])
    route_tp = round(metrics["fraud_recall"] * len(fraud))

    return {
        "split": "hidden_test",
        "scorer_mode": "noisy_or",
        "n_cases": len(scores),
        "n_genuine": len(genuine),
        "n_fraud": len(fraud),
        "threshold": THRESHOLD,
        "bin_edges": BIN_EDGES.tolist(),
        "counts": {
            "genuine": np.histogram(genuine, bins=BIN_EDGES)[0].tolist(),
            "fraud": np.histogram(fraud, bins=BIN_EDGES)[0].tolist(),
        },
        "at_threshold": {
            "rule": "fraud_score >= threshold",
            "TP": int(np.sum(fraud >= THRESHOLD)),
            "FP": int(np.sum(genuine >= THRESHOLD)),
            "TN": int(np.sum(genuine < THRESHOLD)),
            "FN": int(np.sum(fraud < THRESHOLD)),
        },
        "at_final_route": {
            "rule": "route == fraud_review (score threshold + arbiter rules)",
            "TP": route_tp,
            "FP": n_routed - route_tp,
            "TN": len(genuine) - (n_routed - route_tp),
            "FN": len(fraud) - route_tp,
        },
        "mean_score": {
            "genuine": round(float(genuine.mean()), 4),
            "fraud": round(float(fraud.mean()), 4),
        },
    }


def plot_distribution(dist: dict[str, Any], out_path: Path) -> None:
    """Stacked histogram with a broken y-axis: the lowest-score bin dwarfs every other one."""
    edges = np.asarray(dist["bin_edges"])
    genuine = np.asarray(dist["counts"]["genuine"])
    fraud = np.asarray(dist["counts"]["fraud"])
    totals = genuine + fraud
    cm, route = dist["at_threshold"], dist["at_final_route"]

    # y-ranges of the two panels, derived from the tallest and second-tallest bins.
    second, tallest = np.sort(totals)[-2:]
    low_max = int(np.ceil((second + 5) / 10) * 10)
    high_min, high_max = int(tallest) - 12, int(tallest) + 10

    plt.rcParams.update({"font.size": 11, "text.color": INK, "axes.labelcolor": INK})
    fig, (ax_top, ax) = plt.subplots(
        2, 1, sharex=True, figsize=(10, 4.5), gridspec_kw={"height_ratios": [1, 3.4]}
    )
    fig.patch.set_facecolor("white")

    widths = np.diff(edges) * 0.9
    centers = edges[:-1] + np.diff(edges) / 2
    for a in (ax_top, ax):
        a.bar(centers, genuine, widths, color=GENUINE_COLOR, edgecolor="white", linewidth=0.8,
              label=f"Authentiques (n = {dist['n_genuine']}, score moyen {dist['mean_score']['genuine']:.2f})")
        a.bar(centers, fraud, widths, bottom=genuine, color=FRAUD_COLOR, edgecolor="white", linewidth=0.8,
              label=f"Frauduleux (n = {dist['n_fraud']}, score moyen {dist['mean_score']['fraud']:.2f})")
        a.axvline(THRESHOLD, color=INK, ls="--", lw=1.6, zorder=3)
        a.set_axisbelow(True)
        a.grid(axis="y", color=GRID, lw=0.8)
        a.tick_params(colors=MUTED, length=0)
        for side in ("top", "right", "left"):
            a.spines[side].set_visible(False)
        a.spines["bottom"].set_color(MUTED)

    ax_top.set_ylim(high_min, high_max)
    ax_top.yaxis.set_major_locator(MultipleLocator(10))
    ax_top.spines["bottom"].set_visible(False)
    ax.set_ylim(0, low_max + 4)  # headroom keeps the top tick label clear of the break mark
    ax.set_xlim(0, 1)
    ax.tick_params(axis="x", pad=6)
    ax.xaxis.set_major_locator(MultipleLocator(0.1))

    # Diagonal ticks marking the axis break.
    break_style = dict(marker=[(-1, -0.6), (1, 0.6)], markersize=9, ls="none", color=MUTED, clip_on=False)
    ax_top.plot([0], [0], transform=ax_top.transAxes, **break_style)
    ax.plot([0], [1], transform=ax.transAxes, **break_style)

    # Direct count on the truncated bar.
    i = int(np.argmax(totals))
    ax_top.text(edges[i + 1] + 0.006, totals[i],
                f"{genuine[i]} authentiques + {fraud[i]} frauduleux (axe coupé)",
                va="center", ha="left", fontsize=9.5, color=MUTED)

    ax_top.text(THRESHOLD + 0.01, 0.96, f"Seuil du score ≥ {THRESHOLD:.2f}".replace(".", ","),
                transform=ax_top.get_xaxis_transform(), va="top", ha="left",
                fontsize=11, fontweight="bold")

    box = dict(boxstyle="round,pad=0.5", facecolor="white", edgecolor=GRID)
    ax.text(0.355, 0.93,
            f"Sous le seuil\nVrais négatifs : {cm['TN']}\nFaux négatifs : {cm['FN']}",
            transform=ax.get_xaxis_transform(), va="top", ha="center", linespacing=1.5, bbox=box)
    ax.text(0.89, 0.93,
            f"Au-dessus du seuil\nVrais positifs : {cm['TP']}\nFaux positifs : {cm['FP']}",
            transform=ax.get_xaxis_transform(), va="top", ha="center", linespacing=1.5, bbox=box)

    ax.set_xlabel("Score de fraude (Noisy-OR)")

    fig.subplots_adjust(left=0.075, right=0.98, top=0.80, bottom=0.19, hspace=0.09)
    fig.text(0.075, 0.955, f"Distribution du score de fraude — jeu de test caché (N = {dist['n_cases']})",
             fontsize=14, fontweight="bold", va="top")
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(0.067, 0.895), ncols=2,
               frameon=False, fontsize=10.5, handlelength=1.1, handleheight=1.1)
    fig.text(0.016, 0.495, "Nombre de dossiers", rotation=90, va="center", ha="left")
    fig.text(0.98, 0.025,
             f"Comptes sur le score seul. Après règles de routage (file fraud_review) : "
             f"VP {route['TP']}, FP {route['FP']}, VN {route['TN']}, FN {route['FN']}.",
             ha="right", fontsize=9, color=MUTED)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160)
    plt.close(fig)


def main() -> None:
    dist = collect_distribution()
    png = EVAL_OUT_DIR / "plots" / "fraud_score_histogram.png"
    out_json = EVAL_OUT_DIR / "fraud_score_distribution.json"
    plot_distribution(dist, png)
    out_json.write_text(json.dumps(dist, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    cm = dist["at_threshold"]
    print(f"Fraud score histogram (N={dist['n_cases']}) at {THRESHOLD}: "
          f"TP={cm['TP']} FP={cm['FP']} TN={cm['TN']} FN={cm['FN']}")
    print(f"Saved {png.relative_to(REPO_ROOT)} and {out_json.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
