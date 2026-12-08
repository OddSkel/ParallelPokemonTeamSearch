# Parallel Pokémon Team Optimizer

A Node.js/TypeScript implementation of a genetic algorithm (GA) that evaluates Pokémon teams using the Pokémon Showdown simulator. The project compares three scheduling strategies:

- `seq`: sequential evaluation, used as the baseline;
- `fixed`: static partitioning of battles into contiguous blocks, one per worker;
- `steal`: master-mediated work-stealing, dispatching one battle per message.

The repository includes the experimental harness, raw data, analysis scripts, figures, and the final report.

The final report is available at `docs/`.

## 1. Requirements

- **Windows 10/11** for the complete workflow using `start /affinity` and PowerShell.
- **Node.js >= 22** and npm (tested with Node.js v24.21.0).
- **Python 3.11+** (tested with Python 3.14.7), with:
  - `pandas` (tested with 3.0.6);
  - `numpy` (tested with 2.5.4);
  - `matplotlib` (tested with 3.11.2).

Pokémon Showdown (`pokemon-showdown@0.11.11`) is installed as an npm dependency. There is no need to clone the Showdown repository, build the simulator, or start a separate server.

The experiments reported in the paper were run on an Intel Core i7-13620H (6 P-cores with SMT, 4 E-cores, and 16 logical CPUs), running Windows 11 and Pokémon Showdown 0.11.11. Absolute results depend on the machine used.

## 2. Installation

From the repository root, run:

```powershell
npm ci
python -m pip install pandas numpy matplotlib
```

`npm ci` installs the dependencies specified in `package-lock.json`, including `tsx` and `pokemon-showdown@0.11.11`.

If the Pokémon Showdown installation is incomplete or `node_modules/pokemon-showdown` is missing, run `npm ci` again.

## 3. Running the experiments

### Full experiment

The main command is:

```powershell
npm run experiments:run-all
```

On the machine used for the report, execution takes approximately **4–5 hours**. The command runs the following experiment matrices sequentially:

| Matrix | CPUs used | Threads | Points | Runs |
|---|---|---:|---:|---:|
| `expAll` | All 16 logical CPUs | 1, 2, 4, 6, 8, 10, 12, 16 | 17 | 170 |
| `expP` | 6 P-cores with SMT (12 CPUs) | 1, 2, 4, 6, 8, 10, 12 | 15 | 150 |
| `expP1` | 6 P-cores, one logical CPU per core | 1, 2, 4, 6, 8, 12 | 13 | 130 |
| `expE` | 4 E-cores | 1, 2, 4, 8 | 9 | 90 |
| `expSMT` | Two SMT siblings of the same P-core | 2 | 2 | 20 |
| `expNOSMT` | Two distinct physical P-cores | 2 | 2 | 20 |

In total, the experimental matrix contains **58 points and 580 runs**, with 10 repetitions per point. In each matrix, `seq` runs only with one thread; `fixed` and `steal` run with all the listed thread counts.

The default configuration matches the one used in the report:

| Parameter | Value |
|---|---:|
| `pop` | 24 |
| `gens` | 8 |
| `k` (battles per opponent) | 4 |
| `seed` | 1 |
| `reps` | 10 |
| `cooldown` | 15 s |
| `warmup` | 1 |
| `validate` | 0 |
| `order` | `interleaved` |
| `order-seed` | 1 |

Each run executes `24 × 8 × 4 = 768` battles. Seeds depend only on `(base seed, generation, opponent, battle index)`, so every run executes the same battles; only the scheduler changes.

### Quick checks

To inspect the execution plan without running any battles:

```powershell
npm run experiments:run-all -- -DryRun
```

To run a short harness test:

```powershell
npm run experiments:demo
```

The short test writes to `results/demo` and **must not** be used for the main analysis.

### Running only selected matrices

You can select specific matrices:

```powershell
npm run experiments:run-all -- -Only expAll,expP
npm run experiments:run-all -- -Only expAll,expP -GapSeconds 0
```

You can also run each matrix directly:

```powershell
npm run experiments:expAll
npm run experiments:expP
npm run experiments:expP1
npm run experiments:expE
npm run experiments:expSMT
npm run experiments:expNOSMT
```

To choose a different output directory, run the harness directly:

```powershell
npx tsx test/experiments.ts `
  --schedulers seq,fixed,steal `
  --threads 1,2,4,6,8,10,12,16 `
  --reps 10 `
  --affinity all `
  --out results/exp_rerun
```

The `pop`, `gens`, `k`, `seed`, `warmup`, `validate`, `cooldown`, and `order` parameters can also be set explicitly. Their default values are shown in the table above.

### Duration and recommendations

- The full experiment took approximately **4–5 hours** on my machine, including cooldown intervals.
- There is no automatic resume: if a matrix is interrupted, it must be run again from the beginning, and its `manifest.csv` will be overwritten.
- Running the experiment again overwrites files with the same names in `results/exp`. Make a backup if you want to preserve the existing results.
- It is recommended to keep the laptop plugged in, use the **Best performance** power mode, and close other resource-intensive applications.
- The first executions may be faster because of the system's thermal state. Interleaved execution order helps distribute this variation across schedulers.

Progress and errors are recorded in `results/run-all.log`.

Results are stored in:

```text
results/
└── exp/
    └── <affinity-mask>/
        ├── manifest.csv
        └── <scheduler>-t<threads>-s<seed>-r<rep>.json
```

## 4. Analyzing the results

After running the experiments, generate the analysis files with:

```powershell
npm run analyze
```

The script reads `results/exp/*/manifest.csv` and the JSON files for each run. The results are written to `results/analysis`:

| File | Contents |
|---|---|
| `runs.csv` | One row per run, with timings and metrics extracted from the JSON files |
| `summary.csv` | Medians, 95% bootstrap CIs, speedup relative to the `seq` run with the same affinity mask, and efficiency |
| `h1_stats.csv` | H1: direct `fixed/steal` ratio, bootstrap CI, work-stealing advantage, two-sided Mann–Whitney `p_value`, Cliff's δ, and Holm-adjusted `p_holm` for the 25 comparisons |
| `h2_slowdown.csv` | H2: `R = T(t)/T(reference)` per scheduler, the difference `R_fixed - R_steal`, and its bootstrap 95% CI |
| `battle_cost.csv` | Battle cost as a function of the number of threads |

The script also prints the following information to the terminal:

- H1's main criterion, based on the overlap of speedup confidence intervals;
- H1's complementary direct `fixed/steal` comparison and its inference: two-sided Mann–Whitney on `run_ms`, Cliff's δ, and the Holm correction over the 25 comparisons;
- H2: `R = T(t)/T(reference)` per scheduler and the bootstrap difference `R_fixed - R_steal`;
- SMT vs. NOSMT and P vs. P1 comparisons;
- worker utilisation;
- battle cost.

**Statistical details.** All resampling uses 10,000 bootstrap resamples with `SEED = 12345`.
- For H1, the two-sided Mann–Whitney test is applied to the `run_ms` values of `fixed` and `steal` (unpaired, `n = 10` per group) using the normal approximation with tie correction and a 0.5 continuity correction. Cliff's δ is `P(fixed > steal) - P(fixed < steal)`, so `δ = +1` means every fixed run is slower than every steal run. The 25 p-values (four classes at their available thread counts) are corrected with Holm's step-down method and stored in `p_holm`. `significant` marks a direct ratio whose bootstrap CI excludes 1, while `significant_holm` marks `p_holm < 0.05`.
- For H2, `R_fixed` and `R_steal` are median ratios `T(t)/T(reference)` (reference is 6 threads where available; `E` compares 4 to 8 threads and `SMT` compares the SMT siblings with two P-cores). The CI is a percentile bootstrap of `R_fixed - R_steal`; `excludes_zero` marks comparisons whose CI does not contain 0, the direction H2 predicts.

Notes on metrics and data:

- `battle_cost_ms` is the **median of `taskStats.median`**, i.e. the measured cost of one battle. It should not be confused with `run_ms / total_battles`, which represents the inverse of throughput and decreases as the number of threads increases.
- H1's main criterion is the overlap of speedup CIs; the direct `fixed/steal` ratio is a complementary analysis.
- If you use a different results directory (for example, `results/exp_rerun`), change `EXPERIMENTS` in `test/analyze.py` or copy the data to `results/exp`.
- In a Git clone, `.gitignore` ignores `*.json` files. Make sure the per-run JSON files exist in `results/exp` before running `npm run analyze`.

## 5. Generating the figures

After running the analysis, execute:

```powershell
npm run figures
```

The script reads `results/analysis/runs.csv` and generates six PDFs in `results/figures`:

```text
fig01_runtime_all.pdf
fig02_speedup_all.pdf
fig03_battle_cost_all.pdf
fig04_utilization_all.pdf
fig05_speedup_masks.pdf
fig06_smt_vs_nosmt.pdf
```

## 6. Project and results structure

The main results directories are:

```text
results/
├── exp/
│   ├── all/
│   ├── P/
│   ├── P1/
│   ├── E/
│   ├── SMT/
│   └── NOSMT/
├── analysis/
│   ├── runs.csv
│   ├── summary.csv
│   ├── h1_stats.csv
│   ├── h2_slowdown.csv
│   └── battle_cost.csv
└── figures/
    ├── fig01_runtime_all.pdf
    ├── fig02_speedup_all.pdf
    ├── fig03_battle_cost_all.pdf
    ├── fig04_utilization_all.pdf
    ├── fig05_speedup_masks.pdf
    └── fig06_smt_vs_nosmt.pdf
```

`results/exp` contains the primary data. The analysis and figures can be regenerated from these data without running the experiments again.

## 7. Reproducibility and limitations

- **Machine topology:** the `P`, `E`, `P1`, `SMT`, and `NOSMT` aliases in `test/experiments.ts` assume 16 logical CPUs and the topology of the Intel Core i7-13620H. On another machine, adjust `AFFINITY_ALIASES` or pass a hexadecimal mask through `--affinity`.
- **Affinity:** Node.js does not pin individual worker threads to cores. The affinity mask restricts the entire process, including the master, workers, and V8 helper threads.
- **Linux:** per-run affinity uses `taskset`, but `run-all.ps1` is a PowerShell script. On Linux, run the matrices individually (for example, `npm run experiments:expAll`) instead of using `run-all.ps1`.
- **Workload:** the report assumes `24 × 8 × 4 = 768` battles per run. If you change `pop`, `gens`, or `k`, the number of battles and timings will no longer be directly comparable with the report.
- **Variability:** the 10 repetitions measure timing noise, not workload variability. The conclusions apply to this machine, this workload, and this distribution of battle costs.
