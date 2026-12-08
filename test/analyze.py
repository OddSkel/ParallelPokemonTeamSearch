"""Junta os manifestos das experiências e produz as tabelas para o relatório.

Uso:  npm run analyze   (ou: python test/analyze.py)

Entradas:  results/exp/<affinity>/manifest.csv  +  results/exp/<affinity>/*.json
Saídas:    results/analysis/runs.csv                uma linha por run, com métricas do JSON
           results/analysis/summary.csv             mediana + IC 95% por (affinity, scheduler, threads)
           results/analysis/h1_stats.csv            rácio direto fixed/steal + Mann-Whitney, Cliff's delta e Holm
           results/analysis/h2_slowdown.csv         R = T(t)/T(6) e bootstrap de R_fixed - R_steal
           results/analysis/battle_cost.csv         custo real por combate em função das threads
           console                                  comparações H1 / H2 / SMT

Os manifestos originais não são alterados. O CSV mestre é a única fonte para as tabelas;
"análises individuais" são apenas filtros por affinity/scheduler/threads.
"""

from pathlib import Path
from math import erf, sqrt
import json
import re

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
EXPERIMENTS = ROOT / "results" / "exp"
OUTPUT = ROOT / "results" / "analysis"
OUTPUT.mkdir(parents=True, exist_ok=True)

BOOTSTRAP = 10_000
SEED = 12345
rng = np.random.default_rng(SEED)

JSON_NAME = re.compile(r"^(seq|fixed|steal)-t(\d+)-s(\d+)-r(\d+)\.json$")


def ci_median(x: np.ndarray, n: int = BOOTSTRAP) -> tuple[float, float]:
    """IC 95% bootstrap da mediana (não paramétrico, adequado a n=10)."""
    x = np.asarray(x, dtype=float)
    if len(x) < 2:
        return (float("nan"), float("nan"))
    draws = np.median(x[rng.integers(0, len(x), size=(n, len(x)))], axis=1)
    return tuple(np.percentile(draws, [2.5, 97.5]))


def ci_ratio(num: np.ndarray, den: np.ndarray, n: int = BOOTSTRAP) -> tuple[float, float]:
    """IC 95% bootstrap da razão de medianas (ex.: speedup = mediana(seq)/mediana(p)."""
    num, den = np.asarray(num, dtype=float), np.asarray(den, dtype=float)
    if len(num) < 2 or len(den) < 2:
        return (float("nan"), float("nan"))
    a = np.median(num[rng.integers(0, len(num), size=(n, len(num)))], axis=1)
    b = np.median(den[rng.integers(0, len(den), size=(n, len(den)))], axis=1)
    return tuple(np.percentile(a / b, [2.5, 97.5]))


def mann_whitney_p(x: np.ndarray, y: np.ndarray) -> float:
    """Mann-Whitney U bilateral, aproximação normal com correção de empates.

    É a definição usada na Tabela 1: n=10 por grupo, sem normalidade, com
    correção de continuidade de 0.5 e variância corrigida para empates.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n1, n2 = len(x), len(y)
    if n1 == 0 or n2 == 0:
        return float("nan")

    values = np.concatenate([x, y])
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    ranks[order] = np.arange(1, len(values) + 1)

    unique, counts = np.unique(values, return_counts=True)
    for value, count in zip(unique, counts):
        if count > 1:
            tied = np.flatnonzero(values == value)
            ranks[tied] = ranks[tied].mean()

    u1 = ranks[:n1].sum() - n1 * (n1 + 1) / 2
    mu = n1 * n2 / 2
    tie_term = float(np.sum(counts**3 - counts))
    sigma = sqrt(
        n1 * n2 / 12
        * ((n1 + n2 + 1) - tie_term / ((n1 + n2) * (n1 + n2 - 1)))
    )
    if sigma <= 0:
        return 1.0
    z = max(0.0, (abs(u1 - mu) - 0.5) / sigma)
    return float(2 * (1 - 0.5 * (1 + erf(z / sqrt(2)))))


def cliff_delta(x: np.ndarray, y: np.ndarray) -> float:
    """Cliff's delta: P(x > y) - P(x < y), com x=fixed e y=steal."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) == 0 or len(y) == 0:
        return float("nan")
    diff = x[:, None] - y[None, :]
    return float((np.sum(diff > 0) - np.sum(diff < 0)) / diff.size)


def holm_adjust(pvalues: np.ndarray) -> np.ndarray:
    """Holm step-down, devolvendo os p-values ajustados na ordem original."""
    pvalues = np.asarray(pvalues, dtype=float)
    m = len(pvalues)
    adjusted = np.empty(m, dtype=float)
    previous = 0.0
    for rank, index in enumerate(np.argsort(pvalues)):
        value = max(previous, (m - rank) * pvalues[index])
        adjusted[index] = min(1.0, value)
        previous = adjusted[index]
    return adjusted


def ci_ratio_difference(
    fixed_target: np.ndarray,
    fixed_reference: np.ndarray,
    steal_target: np.ndarray,
    steal_reference: np.ndarray,
    rng_h2: np.random.Generator,
    n: int = BOOTSTRAP,
) -> tuple[float, float]:
    """IC 95% bootstrap de R_fixed - R_steal, com R=T(target)/T(reference)."""
    arrays = [
        np.asarray(fixed_target, dtype=float),
        np.asarray(fixed_reference, dtype=float),
        np.asarray(steal_target, dtype=float),
        np.asarray(steal_reference, dtype=float),
    ]
    if any(len(a) < 2 for a in arrays):
        return (float("nan"), float("nan"))

    medians = []
    for values in arrays:
        indices = rng_h2.integers(0, len(values), size=(n, len(values)))
        medians.append(np.median(values[indices], axis=1))

    fixed_ratio = medians[0] / medians[1]
    steal_ratio = medians[2] / medians[3]
    return tuple(np.percentile(fixed_ratio - steal_ratio, [2.5, 97.5]))


def fmt(x: float, digits: int = 1) -> str:
    return "nan" if pd.isna(x) else f"{x:.{digits}f}"


def fmt_p(x: float) -> str:
    if pd.isna(x):
        return "nan"
    return "<0.001" if x < 0.001 else f"{x:.3f}"


# --- 1. Manifestos -> CSV mestre -------------------------------------------------------

manifests = sorted(EXPERIMENTS.glob("*/manifest.csv"))
if not manifests:
    raise SystemExit(f"Sem manifestos em {EXPERIMENTS}")

frames = []
for path in manifests:
    df = pd.read_csv(path)
    df["batch"] = path.parent.name
    df = df.rename(columns={"run": "run_in_batch"})
    frames.append(df)

runs = pd.concat(frames, ignore_index=True)
runs = runs.sort_values(["affinity", "scheduler", "threads", "rep"]).reset_index(drop=True)

key_cols = ["batch", "scheduler", "threads", "rep"]
if runs.duplicated(key_cols).any():
    raise SystemExit("Chaves (batch, scheduler, threads, rep) duplicadas nos manifestos")


# --- 2. JSONs -> métricas extra --------------------------------------------------------

extra = {}
for path in EXPERIMENTS.glob("*/*.json"):
    match = JSON_NAME.match(path.name)
    if not match:
        continue
    doc = json.loads(path.read_text(encoding="utf-8"))
    summary = doc["summary"]
    busy = summary.get("workerBusyMs") or []
    stats = summary.get("taskStats") or {}
    key = (path.parent.name, match.group(1), int(match.group(2)), int(match.group(4)))
    extra[key] = {
        "seed": int(match.group(3)),
        "busy_max_ms": max(busy) if busy else np.nan,
        "busy_mean_ms": float(np.mean(busy)) if busy else np.nan,
        "imbalance": max(busy) / np.mean(busy) if len(busy) > 1 and np.mean(busy) > 0 else np.nan,
        "steals": summary.get("steals"),
        "task_mean_ms": stats.get("mean", np.nan),
        "task_median_ms": stats.get("median", np.nan),
        "task_cv": stats.get("cv", np.nan),
        "task_max_over_median": stats.get("maxOverMedian", np.nan),
        "turns_per_battle": summary.get("turnsPerBattle", np.nan),
        "total_battles": summary.get("totalBattles", np.nan),
        "best_fitness": summary.get("bestFitness", np.nan),
    }

missing = [tuple(r) for r in runs[key_cols].itertuples(index=False, name=None) if tuple(r) not in extra]
if missing:
    print(f"aviso: {len(missing)} runs sem JSON correspondente")
    for key in missing[:5]:
        print("  ", key)

for col in ["seed", "busy_max_ms", "busy_mean_ms", "imbalance", "steals",
            "task_mean_ms", "task_median_ms", "task_cv", "task_max_over_median",
            "turns_per_battle", "total_battles", "best_fitness"]:
    runs[col] = [extra.get(tuple(row), {}).get(col, np.nan) for row in runs[key_cols].itertuples(index=False, name=None)]

# Utilização: fracção do tempo de avaliação em que os workers estão ocupados.
# max/mean das somas por worker esconde desequilíbrios que se compensam entre gerações;
# a utilização capta o tempo ocioso que o work-stealing consegue recuperar.
runs["utilization"] = np.where(runs.eval_ms > 0, runs.busy_mean_ms / runs.eval_ms, np.nan)

# Custo real de um combate = mediana dos taskMs dessa run (768 tarefas).
# Não confundir com run_ms/total_battles: essa é a inversa do throughput e desce com as
# threads; o custo por tarefa sobe com a contenção e é o que explica o teto do speedup.
runs["battle_cost_ms"] = runs.task_median_ms
fallback = runs.battle_cost_ms.isna() & (runs.total_battles > 0)
parallel = fallback & runs.busy_mean_ms.notna()
runs.loc[parallel, "battle_cost_ms"] = (
    runs.loc[parallel, "busy_mean_ms"] * runs.loc[parallel, "threads"]
    / runs.loc[parallel, "total_battles"]
)
sequential = fallback & runs.scheduler.eq("seq")
runs.loc[sequential, "battle_cost_ms"] = (
    runs.loc[sequential, "eval_ms"] / runs.loc[sequential, "total_battles"]
)
if fallback.any():
    print(f"aviso: {int(fallback.sum())} runs sem taskStats.median; usei busy/eval como fallback")

runs.to_csv(OUTPUT / "runs.csv", index=False)


# --- 3. Resumo: mediana + IC 95% -------------------------------------------------------

rows = []
arrays = {}
for key, group in runs.groupby(["affinity", "scheduler", "threads"], sort=True):
    affinity, scheduler, threads = key
    arrays[key] = {
        "run_ms": group.run_ms.to_numpy(),
        "eval_ms": group.eval_ms.to_numpy(),
    }
    runs_lo, runs_hi = ci_median(arrays[key]["run_ms"])
    eval_lo, eval_hi = ci_median(arrays[key]["eval_ms"])
    cost_lo, cost_hi = ci_median(group.battle_cost_ms.to_numpy())
    rows.append({
        "affinity": affinity,
        "scheduler": scheduler,
        "threads": threads,
        "n": len(group),
        "run_median_ms": group.run_ms.median(),
        "run_ci_lo_ms": runs_lo,
        "run_ci_hi_ms": runs_hi,
        "eval_median_ms": group.eval_ms.median(),
        "eval_ci_lo_ms": eval_lo,
        "eval_ci_hi_ms": eval_hi,
        "serial_median_ms": group.serial_ms.median(),
        "utilization_median": group.utilization.median(),
        "imbalance_median": group.imbalance.median(),
        "battle_cost_median_ms": group.battle_cost_ms.median(),
        "battle_cost_ci_lo_ms": cost_lo,
        "battle_cost_ci_hi_ms": cost_hi,
        "steals_mean": group.steals.mean(),
        "task_mean_median_ms": group.task_mean_ms.median(),
        "task_cv_median": group.task_cv.median(),
        "turns_per_battle_median": group.turns_per_battle.median(),
        "total_battles": group.total_battles.median(),
    })

summary = pd.DataFrame(rows)

# Linha de base: seq t=1 dentro da mesma máscara (SMT/NOSMT não têm seq -> NaN).
base = summary[(summary.scheduler == "seq") & (summary.threads == 1)].set_index("affinity")
for col in ["speedup", "speedup_ci_lo", "speedup_ci_hi"]:
    summary[col] = np.nan

for i, row in summary.iterrows():
    affinity = row["affinity"]
    if affinity not in base.index:
        continue
    seq_arrays = arrays[(affinity, "seq", 1)]
    point_arrays = arrays[(affinity, row["scheduler"], int(row["threads"]))]
    ratio = base.loc[affinity, "run_median_ms"] / row["run_median_ms"]
    lo, hi = ci_ratio(seq_arrays["run_ms"], point_arrays["run_ms"])
    summary.at[i, "speedup"] = ratio
    summary.at[i, "speedup_ci_lo"] = lo
    summary.at[i, "speedup_ci_hi"] = hi

summary["efficiency"] = summary.speedup / summary.threads
summary = summary.sort_values(["affinity", "scheduler", "threads"]).reset_index(drop=True)
summary.to_csv(OUTPUT / "summary.csv", index=False)
summary[
    ["affinity", "scheduler", "threads", "n", "battle_cost_median_ms",
     "battle_cost_ci_lo_ms", "battle_cost_ci_hi_ms"]
].to_csv(OUTPUT / "battle_cost.csv", index=False)
old_per_battle = OUTPUT / "per_battle.csv"
if old_per_battle.exists():
    old_per_battle.unlink()  # ficheiro antigo media throughput, não custo por combate


def get(affinity: str, scheduler: str, threads: int) -> pd.Series | None:
    hit = summary[(summary.affinity == affinity) & (summary.scheduler == scheduler) & (summary.threads == threads)]
    return hit.iloc[0] if len(hit) else None


def overlap(a: pd.Series, b: pd.Series) -> bool:
    """True se os ICs de speedup se sobrepõem."""
    return not (a.speedup_ci_hi < b.speedup_ci_lo or b.speedup_ci_hi < a.speedup_ci_lo)


# --- 4. Comparações -------------------------------------------------------------------

print("\n=== DADOS ===")
print(f"manifestos: {len(manifests)} | runs: {len(runs)} | pontos: {len(summary)}")
print(f"CSV mestre: {OUTPUT / 'runs.csv'}")
print(f"Resumo:     {OUTPUT / 'summary.csv'}")

print("\n=== H1: work-stealing vs fixed (ICs de speedup) ===")
for affinity in ["all", "P", "P1", "E"]:
    threads_list = sorted(set(summary[summary.affinity == affinity].threads))
    for threads in [t for t in threads_list if t >= 8]:
        fixed, steal = get(affinity, "fixed", threads), get(affinity, "steal", threads)
        if fixed is None or steal is None:
            continue
        verdict = "refutada (CIs sobrepõem-se)" if overlap(fixed, steal) else "suportada (CIs separados)"
        print(
            f"  {affinity:5s} t={threads:2d}  fixed {fmt(fixed.speedup,2)} [{fmt(fixed.speedup_ci_lo,2)}, {fmt(fixed.speedup_ci_hi,2)}]"
            f"  steal {fmt(steal.speedup,2)} [{fmt(steal.speedup_ci_lo,2)}, {fmt(steal.speedup_ci_hi,2)}]"
            f"  -> {verdict}"
        )

# Complemento: comparação direta, sem divider pelo seq. O IC do speedup herda o ruído do
# baseline (o seq t=1 tem CV de alguns %), que pode esconder uma diferença de 2–3% entre
# fixed e steal. O critério principal da proposta continua a ser o teste acima.
comp_rows = []
print("\n=== H1 (complemento): rácio direto fixed/steal, sem o baseline seq ===")
print("    rácio = mediana(fixed)/mediana(steal); >1 => steal mais rápido; IC a incluir 1 => sem diferença.")
print("    ATENÇÃO: critério principal da proposta é a secção anterior (CIs de speedup).")
for affinity in ["all", "P", "P1", "E"]:
    for threads in sorted(set(summary[summary.affinity == affinity].threads)):
        fixed, steal = get(affinity, "fixed", threads), get(affinity, "steal", threads)
        if fixed is None or steal is None:
            continue
        ratio = fixed.run_median_ms / steal.run_median_ms
        lo, hi = ci_ratio(arrays[(affinity, "fixed", threads)]["run_ms"],
                          arrays[(affinity, "steal", threads)]["run_ms"])
        significant = not (lo <= 1.0 <= hi)
        comp_rows.append({
            "affinity": affinity,
            "threads": threads,
            "fixed_median_ms": fixed.run_median_ms,
            "steal_median_ms": steal.run_median_ms,
            "ratio_fixed_over_steal": ratio,
            "ratio_ci_lo": lo,
            "ratio_ci_hi": hi,
            "steal_advantage_pct": (ratio - 1) * 100,
            "significant": significant,
        })
        print(
            f"  {affinity:5s} t={threads:2d}  rácio {fmt(ratio,3)} [{fmt(lo,3)}, {fmt(hi,3)}]"
            f"  vantagem steal {fmt((ratio-1)*100,1)}%  "
            f"{'significativo' if significant else 'não significativo'}"
        )
# --- 5. H1: rácio direto + Mann-Whitney, Cliff's delta e Holm --------------------------
h1_rows = []
for row in comp_rows:
    affinity = row["affinity"]
    threads = int(row["threads"])
    fixed = arrays[(affinity, "fixed", threads)]["run_ms"]
    steal = arrays[(affinity, "steal", threads)]["run_ms"]
    h1_rows.append({
        **row,
        "n_fixed": len(fixed),
        "n_steal": len(steal),
        "delta": cliff_delta(fixed, steal),
        "p_value": mann_whitney_p(fixed, steal),
    })

h1 = pd.DataFrame(h1_rows)
h1["p_holm"] = holm_adjust(h1.p_value.to_numpy())
h1["significant_holm"] = h1.p_holm < 0.05
h1 = h1[[
    "affinity", "threads", "n_fixed", "n_steal",
    "fixed_median_ms", "steal_median_ms", "ratio_fixed_over_steal",
    "ratio_ci_lo", "ratio_ci_hi", "steal_advantage_pct", "significant",
    "delta", "p_value", "p_holm", "significant_holm",
]]
h1.to_csv(OUTPUT / "h1_stats.csv", index=False)

print("\n=== H1 (inferência): Mann-Whitney, Cliff's delta e Holm ===")
print("    p bilateral com correção de empates; p_adj = Holm sobre 25 comparações.")
for row in h1.itertuples(index=False):
    print(
        f"  {row.affinity:5s} t={int(row.threads):2d}  "
        f"delta {row.delta:+.2f}  p={fmt_p(row.p_value)}  "
        f"p_adj={fmt_p(row.p_holm)}"
        f"{'  *' if row.significant_holm else ''}"
    )

# --- 6. H2: R=T(t)/T(6) e bootstrap de R_fixed - R_steal -------------------------------
print("\n=== H2: R=T(t)/T(6) e bootstrap de R_fixed - R_steal ===")
print("    R = mediana(T_target)/mediana(T_reference); IC bootstrap de R_fixed - R_steal.")
h2_specs = [
    ("all", "6->8", "all", "all", 6, 8),
    ("all", "6->10", "all", "all", 6, 10),
    ("all", "6->12", "all", "all", 6, 12),
    ("all", "6->16", "all", "all", 6, 16),
    ("P", "6->8", "P", "P", 6, 8),
    ("P", "6->10", "P", "P", 6, 10),
    ("P", "6->12", "P", "P", 6, 12),
    ("P1", "6->8", "P1", "P1", 6, 8),
    ("P1", "6->12", "P1", "P1", 6, 12),
    ("E", "4->8", "E", "E", 4, 8),
    ("SMT", "NOSMT->SMT", "SMT", "NOSMT", 2, 2),
]

rng_h2 = np.random.default_rng(SEED)
h2_rows = []
for class_label, comparison, target_affinity, reference_affinity, reference_threads, target_threads in h2_specs:
    fixed_target = arrays.get((target_affinity, "fixed", target_threads))
    fixed_reference = arrays.get((reference_affinity, "fixed", reference_threads))
    steal_target = arrays.get((target_affinity, "steal", target_threads))
    steal_reference = arrays.get((reference_affinity, "steal", reference_threads))
    if any(x is None for x in [fixed_target, fixed_reference, steal_target, steal_reference]):
        print(f"  aviso: faltam dados para {class_label} {comparison}")
        continue

    fixed_target_ms = fixed_target["run_ms"]
    fixed_reference_ms = fixed_reference["run_ms"]
    steal_target_ms = steal_target["run_ms"]
    steal_reference_ms = steal_reference["run_ms"]
    r_fixed = float(np.median(fixed_target_ms) / np.median(fixed_reference_ms))
    r_steal = float(np.median(steal_target_ms) / np.median(steal_reference_ms))
    difference = r_fixed - r_steal
    ci_lo, ci_hi = ci_ratio_difference(
        fixed_target_ms, fixed_reference_ms,
        steal_target_ms, steal_reference_ms,
        rng_h2,
    )
    h2_rows.append({
        "class": class_label,
        "comparison": comparison,
        "reference_threads": reference_threads,
        "target_threads": target_threads,
        "R_fixed": r_fixed,
        "R_steal": r_steal,
        "difference": difference,
        "ci_lo": ci_lo,
        "ci_hi": ci_hi,
        "excludes_zero": not (ci_lo <= 0 <= ci_hi),
    })
    print(
        f"  {class_label:4s} {comparison:10s}  "
        f"R_fixed {r_fixed:.3f}  R_steal {r_steal:.3f}  "
        f"dif {difference:+.3f} [{ci_lo:+.3f}, {ci_hi:+.3f}]"
        f"{'  *' if not (ci_lo <= 0 <= ci_hi) else ''}"
    )

pd.DataFrame(h2_rows).to_csv(OUTPUT / "h2_slowdown.csv", index=False)

print("\n=== SMT: 2 threads, dois irmãos vs dois cores ===")
for scheduler in ["fixed", "steal"]:
    smt, nosmt = get("SMT", scheduler, 2), get("NOSMT", scheduler, 2)
    if smt is None or nosmt is None:
        continue
    lo, hi = ci_ratio(arrays[("NOSMT", scheduler, 2)]["run_ms"], arrays[("SMT", scheduler, 2)]["run_ms"])
    print(
        f"  {scheduler:5s}  SMT {fmt(smt.run_median_ms/1000)} s  NOSMT {fmt(nosmt.run_median_ms/1000)} s"
        f"  ganho SMT {fmt(nosmt.run_median_ms/smt.run_median_ms,2)}x [{fmt(lo,2)}, {fmt(hi,2)}]"
    )

print("\n=== P vs P1 (mesmos 6 cores físicos; >6 threads = sobre-subscrição em P1) ===")
for threads in [8, 12]:
    for scheduler in ["fixed", "steal"]:
        p, p1 = get("P", scheduler, threads), get("P1", scheduler, threads)
        if p is None or p1 is None:
            continue
        print(
            f"  {scheduler:5s} t={threads:2d}  P {fmt(p.run_median_ms/1000)} s  P1 {fmt(p1.run_median_ms/1000)} s"
            f"  rácio P1/P {fmt(p1.run_median_ms/p.run_median_ms,2)}"
        )

print("\n=== Utilização = busy_mean/eval_ms (1 = sem tempo ocioso) ===")
print("    max/mean das somas por worker fica como complemento (pode compensar entre gerações).")
for affinity in ["all", "P", "P1", "E"]:
    for scheduler in ["fixed", "steal"]:
        vals = [get(affinity, scheduler, t) for t in sorted(set(summary[summary.affinity == affinity].threads))]
        vals = [v for v in vals if v is not None and v.threads > 1]
        if vals:
            print(
                f"  {affinity:5s} {scheduler:5s}: "
                + ", ".join(
                    f"t{int(v.threads)}={fmt(v.utilization_median,2)} (imb {fmt(v.imbalance_median,2)})"
                    for v in vals
                )
            )

print("\n=== Custo por combate (mediana dos taskMs, ms) — explica o teto ===")
print("    Sobe com as threads (contenção/SMT); run_ms/768 é throughput e desce, não mede isto.")
for affinity in ["all", "P", "P1", "E"]:
    for scheduler in ["fixed", "steal"]:
        vals = [get(affinity, scheduler, t) for t in sorted(set(summary[summary.affinity == affinity].threads))]
        vals = [v for v in vals if v is not None]
        if vals:
            print(
                f"  {affinity:5s} {scheduler:5s}: "
                + ", ".join(f"t{int(v.threads)}={fmt(v.battle_cost_median_ms,1)}" for v in vals)
            )
print(f"    CSV para gráfico: {OUTPUT / 'battle_cost.csv'}")
