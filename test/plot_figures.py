"""Gera as seis figuras do artigo a partir de results/analysis/runs.csv.

Uso:  npm run figures   (ou: python test/plot_figures.py)

Saída (PDF vetorial, pronto para LaTeX):
    results/figures/fig01_runtime_all.pdf
    results/figures/fig02_speedup_all.pdf
    results/figures/fig03_battle_cost_all.pdf
    results/figures/fig04_utilization_all.pdf
    results/figures/fig05_speedup_masks.pdf
    results/figures/fig06_smt_vs_nosmt.pdf

As figuras 1--4 e 6 têm largura de coluna (~3.3 in) e fonte de 7 pt.
A fig05 é 2x2 e deve ser incluída com figure* (largura total).

As caixas têm n=10 runs. Os pontos individuais são sobrepostos ao boxplot
e os outliers não são omitidos, excepto no fig02 (ver nota abaixo).
"""

from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "results" / "analysis" / "runs.csv"
OUTPUT = ROOT / "results" / "figures"
OUTPUT.mkdir(parents=True, exist_ok=True)

SCHEDULERS = ["fixed", "steal"]
COLORS = {
    "fixed": "#4C72B0",
    "steal": "#DD8452",
    "seq": "#7F7F7F",
}
LABELS = {
    "fixed": "Static (fixed)",
    "steal": "Dynamic (steal)",
}
MASK_LABELS = {
    "all": "All logical CPUs",
    "P": "P-cores with SMT",
    "P1": "P-cores without SMT (P1)",
    "E": "E-cores",
}

FIGSIZE_SINGLE = (3.3, 2.05)
FIGSIZE_MULTI = (6.7, 4.25)
SPEEDUP_CAP = 3.0

RNG = np.random.default_rng(20261206)

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["DejaVu Serif"],
    "mathtext.fontset": "dejavuserif",
    "font.size": 7,
    "axes.labelsize": 7,
    "axes.titlesize": 7,
    "legend.fontsize": 6,
    "xtick.labelsize": 6,
    "ytick.labelsize": 6,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "xtick.major.size": 2.5,
    "ytick.major.size": 2.5,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid.axis": "y",
    "grid.color": "0.90",
    "grid.linewidth": 0.5,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
})


def thread_positions(threads):
    """Categorias igualmente espaçadas; os rótulos continuam a ser os threads reais."""
    return {value: i for i, value in enumerate(threads)}


def set_thread_axis(ax, threads):
    ax.set_xticks(range(len(threads)), [str(t) for t in threads])
    ax.set_xlim(-0.5, len(threads) - 0.5)
    ax.set_xlabel("Threads")


def draw_box(ax, values, position, color, width=0.32, jitter=0.055):
    """Boxplot de um grupo, com os pontos individuais sobrepostos."""
    values = np.asarray([v for v in values if np.isfinite(v)], dtype=float)
    if values.size == 0:
        return

    ax.boxplot(
        [values],
        positions=[position],
        widths=width,
        patch_artist=True,
        showfliers=False,          # os outliers aparecem nos pontos sobrepostos
        manage_ticks=False,
        boxprops=dict(facecolor=color, edgecolor="black", linewidth=0.5, alpha=0.75),
        medianprops=dict(color="black", linewidth=0.9),
        whiskerprops=dict(color="black", linewidth=0.5),
        capprops=dict(color="black", linewidth=0.5),
    )

    xs = position + RNG.uniform(-jitter, jitter, size=values.size)
    ax.scatter(
        xs,
        values,
        s=4,
        color=color,
        edgecolors="black",
        linewidths=0.2,
        alpha=0.85,
        zorder=3,
    )


def draw_scheduler_boxes(ax, frame, ycol, threads, width=0.32, offset=0.18):
    positions = thread_positions(threads)
    for i, scheduler in enumerate(SCHEDULERS):
        for threads_value in threads:
            values = frame[
                (frame.scheduler == scheduler) & (frame.threads == threads_value)
            ][ycol].to_numpy()
            draw_box(
                ax,
                values,
                positions[threads_value] + (i - 0.5) * 2 * offset,
                COLORS[scheduler],
                width=width,
            )


def scheduler_handles():
    return [
        Patch(facecolor=COLORS[s], edgecolor="black", linewidth=0.5, label=LABELS[s])
        for s in SCHEDULERS
    ]


def speedup_frame(runs, mask):
    """Speedup por run: mediana do seq t=1 da mesma máscara / run_ms."""
    seq = runs[
        (runs.affinity == mask)
        & (runs.scheduler == "seq")
        & (runs.threads == 1)
    ]
    if seq.empty:
        raise SystemExit(f"No seq t=1 baseline for mask {mask!r}")

    base_ms = float(seq.run_ms.median())
    frame = runs[
        (runs.affinity == mask) & runs.scheduler.isin(SCHEDULERS)
    ].copy()
    frame["speedup"] = base_ms / frame.run_ms
    return frame, base_ms


def padded_limits(values, fraction=0.06):
    lo = float(np.nanmin(values))
    hi = float(np.nanmax(values))
    pad = (hi - lo) * fraction
    return lo - pad, hi + pad


def save(fig, name):
    # PDF apenas: é vectorial e é o formato usado pelo LaTeX.
    fig.savefig(OUTPUT / f"{name}.pdf")
    plt.close(fig)
    print(f"  {name}.pdf")


def fig01_runtime_all(runs):
    frame = runs[(runs.affinity == "all") & runs.scheduler.isin(SCHEDULERS)].copy()
    frame["run_s"] = frame.run_ms / 1000.0
    threads = sorted(frame.threads.unique())
    seq = runs[
        (runs.affinity == "all")
        & (runs.scheduler == "seq")
        & (runs.threads == 1)
    ]
    seq_s = float(seq.run_ms.median()) / 1000.0

    fig, ax = plt.subplots(figsize=FIGSIZE_SINGLE)
    draw_scheduler_boxes(ax, frame, "run_s", threads)
    set_thread_axis(ax, threads)

    ax.axhline(seq_s, color=COLORS["seq"], linestyle="--", linewidth=0.7, zorder=1)
    ax.text(
        len(threads) - 0.55, seq_s + 0.35, "seq t=1",
        ha="right", va="bottom", fontsize=6, color="0.35",
    )

    ymin, ymax = padded_limits(frame.run_s, fraction=0.06)
    ax.set_ylim(ymin, ymax)
    ax.set_ylabel("Wall-clock time (s)")
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    # A legenda fica em baixo, longe da linha da sequencial.
    ax.legend(handles=scheduler_handles(), loc="lower left", frameon=False)
    fig.tight_layout()
    save(fig, "fig01_runtime_all")


def fig02_speedup_all(runs):
    frame, _ = speedup_frame(runs, "all")
    threads = sorted(frame.threads.unique())
    excluded = frame[frame.speedup > SPEEDUP_CAP]
    clipped = len(excluded)

    fig, ax = plt.subplots(figsize=FIGSIZE_SINGLE)
    draw_scheduler_boxes(ax, frame, "speedup", threads)
    set_thread_axis(ax, threads)
    ax.axhline(1.0, color="0.35", linestyle="--", linewidth=0.7, zorder=1)
    ax.set_ylim(0.90, SPEEDUP_CAP)
    ax.set_ylabel("Speedup vs sequential")
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    ax.legend(handles=scheduler_handles(), loc="upper left", frameon=False)
    if clipped:
        ax.text(
            0.98, 0.96, f"{clipped} points >{SPEEDUP_CAP:.1f} clipped",
            transform=ax.transAxes, ha="right", va="top",
            fontsize=5.8, color="0.35",
        )
        print(f"  fig02: {clipped} points above {SPEEDUP_CAP:.1f} clipped")
    fig.tight_layout()
    save(fig, "fig02_speedup_all")


def fig03_battle_cost_all(runs):
    frame = runs[(runs.affinity == "all") & runs.scheduler.isin(SCHEDULERS)]
    threads = sorted(frame.threads.unique())
    seq = runs[
        (runs.affinity == "all")
        & (runs.scheduler == "seq")
        & (runs.threads == 1)
    ]
    seq_ms = float(seq.battle_cost_ms.median())

    fig, ax = plt.subplots(figsize=FIGSIZE_SINGLE)
    draw_scheduler_boxes(ax, frame, "battle_cost_ms", threads)
    set_thread_axis(ax, threads)

    ax.axhline(seq_ms, color=COLORS["seq"], linestyle="--", linewidth=0.7, zorder=1)
    ax.text(
        len(threads) - 0.55, seq_ms + 4.0, "seq t=1",
        ha="right", va="bottom", fontsize=6, color="0.35",
    )

    ymin, ymax = padded_limits(frame.battle_cost_ms, fraction=0.06)
    ax.set_ylim(ymin, ymax)
    ax.set_ylabel("Battle cost (ms)")
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    ax.legend(handles=scheduler_handles(), loc="upper left", frameon=False)
    fig.tight_layout()
    save(fig, "fig03_battle_cost_all")


def fig04_utilization_all(runs):
    frame = runs[(runs.affinity == "all") & runs.scheduler.isin(SCHEDULERS)]
    thread_counts = sorted(frame.threads.unique())

    fig, ax = plt.subplots(figsize=FIGSIZE_SINGLE)
    draw_scheduler_boxes(ax, frame, "utilization", thread_counts)
    set_thread_axis(ax, thread_counts)
    ax.axhline(1.0, color="0.35", linestyle="--", linewidth=0.7, zorder=1)
    ax.set_ylim(0.80, 1.01)
    ax.set_ylabel("Utilization (busy / eval)")
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    ax.legend(handles=scheduler_handles(), loc="lower left", frameon=False)
    fig.tight_layout()
    save(fig, "fig04_utilization_all")


def fig05_speedup_masks(runs):
    masks = ["all", "P", "P1", "E"]
    fig, axes = plt.subplots(2, 2, figsize=FIGSIZE_MULTI, sharey=True)
    axes = axes.ravel()

    for ax, mask in zip(axes, masks):
        frame, _ = speedup_frame(runs, mask)
        threads = sorted(frame.threads.unique())
        draw_scheduler_boxes(ax, frame, "speedup", threads)
        set_thread_axis(ax, threads)
        ax.axhline(1.0, color="0.35", linestyle="--", linewidth=0.7, zorder=1)
        ax.set_title(MASK_LABELS[mask])
        ax.set_ylim(0.85, SPEEDUP_CAP)
        ax.set_ylabel("Speedup vs seq.\n(own class)")
        ax.grid(True, axis="y")
        ax.set_axisbelow(True)

        if mask == "P1":
            # Em cima, longe da linha y=1 e das caixas de t=12.
            ax.text(
                0.98, 0.96, ">6 threads: oversubscription",
                transform=ax.transAxes, ha="right", va="top",
                fontsize=6, color="0.35",
            )

    fig.legend(
        handles=scheduler_handles(),
        loc="lower center",
        ncol=2,
        frameon=False,
        bbox_to_anchor=(0.5, 0.005),
    )
    fig.tight_layout(rect=(0, 0.055, 1, 1))
    save(fig, "fig05_speedup_masks")


def fig06_smt_vs_nosmt(runs):
    frame = runs[
        runs.affinity.isin(["SMT", "NOSMT"]) & (runs.threads == 2)
    ].copy()
    frame["run_s"] = frame.run_ms / 1000.0
    positions = {"SMT": 0.0, "NOSMT": 1.0}
    labels = ["SMT siblings\n(2 threads)", "Distinct P-cores\n(2 threads)"]

    fig, ax = plt.subplots(figsize=FIGSIZE_SINGLE)
    for i, scheduler in enumerate(SCHEDULERS):
        for mask, base_position in positions.items():
            values = frame[
                (frame.scheduler == scheduler) & (frame.affinity == mask)
            ].run_s.to_numpy()
            draw_box(
                ax,
                values,
                base_position + (i - 0.5) * 0.36,
                COLORS[scheduler],
                width=0.30,
            )

    smt_ms = float(frame[frame.affinity == "SMT"].run_ms.median())
    nosmt_ms = float(frame[frame.affinity == "NOSMT"].run_ms.median())
    ratio = smt_ms / nosmt_ms
    ax.text(
        0.02, 0.96,
        f"SMT ≈ {ratio:.2f}× slower",
        transform=ax.transAxes, ha="left", va="top", fontsize=7,
    )
    ax.set_xticks([positions["SMT"], positions["NOSMT"]], labels)
    ax.set_xlim(-0.5, 1.5)
    ymin, ymax = padded_limits(frame.run_s, fraction=0.15)
    ax.set_ylim(ymin, ymax)
    ax.set_ylabel("Wall-clock time (s)")
    ax.grid(True, axis="y")
    ax.set_axisbelow(True)
    ax.legend(handles=scheduler_handles(), loc="upper right", frameon=False)
    fig.tight_layout()
    save(fig, "fig06_smt_vs_nosmt")


def main():
    if not RUNS.exists():
        raise SystemExit(f"Missing {RUNS}. Run first: npm run analyze")

    # O pedido é PDF; remove PNG antigos para não deixar versões desactualizadas.
    for old_png in OUTPUT.glob("fig*.png"):
        old_png.unlink()

    runs = pd.read_csv(RUNS)
    print(f"runs: {len(runs)}")
    print(f"figures: {OUTPUT}")

    fig01_runtime_all(runs)
    fig02_speedup_all(runs)
    fig03_battle_cost_all(runs)
    fig04_utilization_all(runs)
    fig05_speedup_masks(runs)
    fig06_smt_vs_nosmt(runs)


if __name__ == "__main__":
    main()
