"""Training curves for the slides and the report: validation loss vs epoch for every trained condition.

    uv run python experiment/plot_curves.py      # -> outputs/analysis/val_curves.{png,pdf}, train_curves.{png,pdf}

Reads runs/<condition>/log.jsonl (written by train.py). The x-axis is the epoch, so the long run (both, 1986 steps)
and the short ones (human, herald_matched, 112 steps) share one scale.
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # no window: write files only
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs" / "analysis"

# condition -> (label, colour). Fixed categorical order (blue, orange, aqua): colour follows the condition.
RUNS = {"both": ("both (Herald 15k + human)", "#257de0"),
        "human": ("human only (885)", "#f47230"),
        "herald_matched": ("Herald only (885)", "#00b894")}
INK, MUTED, GRID = "#1d1d1f", "#6b6b70", "#e3e3e0"


def load(condition: str) -> list[dict]:
    path = ROOT / "runs" / condition / "log.jsonl"
    return [json.loads(line) for line in path.open() if line.strip()]


def style(ax, title: str, ylabel: str) -> None:
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.set_xlabel("epoch", color=MUTED)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED)
    ax.set_xticks([0, 0.5, 1, 1.5, 2])


def end_labels(ax, ends: list[tuple[float, float, str]]) -> None:
    """Label each line's last value; labels closer than 4% of the y-range are pushed apart (no overlap)."""
    lo, hi = ax.get_ylim()
    gap = 0.04 * (hi - lo)
    ends = sorted(ends, key=lambda e: e[1])
    placed = []
    for x, y, color in ends:
        ty = max(y, placed[-1] + gap) if placed else y
        placed.append(ty)
        ax.plot([x], [y], "o", color=color, markersize=5, markeredgecolor="white", markeredgewidth=1.5)
        ax.annotate(f"{y:.2f}", (x, ty), xytext=(6, 0), textcoords="offset points", va="center",
                    fontsize=8.5, color=INK)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. validation loss: overall and on the human-written references (two panels, one y-scale each)
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.9))
    ends = {0: [], 1: []}
    for cond, (label, color) in RUNS.items():
        val = [r for r in load(cond) if "val/loss" in r]
        x = [r["epoch"] for r in val]
        for j, key in enumerate(("val/loss", "val/loss_human")):
            y = [r[key] for r in val]
            axes[j].plot(x, y, color=color, linewidth=2, label=label, marker="o", markersize=3.5)
            ends[j].append((x[-1], y[-1], color))
    style(axes[0], "Validation loss (all 582 val pairs)", "cross-entropy per answer token")
    style(axes[1], "Validation loss on human-written references", "cross-entropy per answer token")
    for j, ax in enumerate(axes):
        ax.set_xlim(-0.05, 2.3)
        end_labels(ax, ends[j])
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0.08, 1, 1))  # leave room for the legend below the panels
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"val_curves.{ext}", dpi=200)

    # 2. training loss (every logged step), smoothed with a running mean over 10 log points
    fig, ax = plt.subplots(figsize=(6, 3.4))
    for cond, (label, color) in RUNS.items():
        tr = [r for r in load(cond) if "train/loss" in r]
        steps_per_epoch = max(r["step"] for r in tr) / 2  # every run is 2 epochs
        x = [r["step"] / steps_per_epoch for r in tr]
        y = [r["train/loss"] for r in tr]
        k = 10
        smooth = [sum(y[max(0, i - k + 1):i + 1]) / len(y[max(0, i - k + 1):i + 1]) for i in range(len(y))]
        ax.plot(x, smooth, color=color, linewidth=2, label=label)
    style(ax, "Training loss (running mean of 10 logged steps)", "cross-entropy per answer token")
    ax.legend(frameon=False, fontsize=8.5)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"train_curves.{ext}", dpi=200)
    print(f"wrote {OUT}/val_curves.(png|pdf) and train_curves.(png|pdf)")


if __name__ == "__main__":
    main()
