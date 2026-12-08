# Parallel Pokémon Team Optimizer

Implementação em Node.js/TypeScript de um algoritmo genético (GA) que avalia equipas de Pokémon com o simulador Pokémon Showdown. O programa compara três escalonadores:

- `seq`: avaliação sequencial, usada como linha de base;
- `fixed`: partição estática em blocos contíguos, um por worker;
- `steal`: work-stealing mediado pelo master, com uma batalha por mensagem.

O repositório inclui o harness de experiências, os resultados em bruto, o script de análise, os gráficos e o relatório final.

## Comandos mínimos

```powershell
npm ci
python -m pip install pandas numpy matplotlib

npm run experiments:run-all
npm run analyze
npm run figures
```

O comando `npm run experiments:run-all` demora algumas horas; `npm run analyze` e `npm run figures` demoram segundos e podem ser repetidos a partir dos dados já existentes em `results/exp`.

## Requisitos

- **Windows 10/11** para o fluxo completo com `start /affinity` e PowerShell.
- **Node.js >= 22** (testado com v24.21.0) e npm.
- **Pokémon Showdown 0.11.11**, instalado como dependência npm; não é preciso clonar o servidor nem arrancar um processo à parte.
- **Python 3.11+** (testado com 3.14.7) com:
  - `pandas` (testado com 3.0.6)
  - `numpy` (testado com 2.5.4)
  - `matplotlib` (testado com 3.11.2)
- Opcional, apenas para compilar o relatório: uma distribuição LaTeX com `pdflatex` e `bibtex`.

As experiências foram medidas num Intel Core i7-13620H (6 P-cores com SMT, 4 E-cores, 16 CPUs lógicas), Windows 11 e Pokémon Showdown 0.11.11. Os resultados absolutos dependem da máquina; os aliases de afinidade em `test/experiments.ts` assumem esta topologia.

## Instalação

```powershell
npm ci
python -m pip install pandas numpy matplotlib
```

`npm ci` usa o `package-lock.json` e instala também o `tsx` e o `pokemon-showdown@0.11.11`.

### Pokémon Showdown

O simulador vem do pacote npm `pokemon-showdown`, fixado em `package.json` na versão `0.11.11`. O `npm ci` instala o pacote completo, incluindo `dist/` e `data/`; **não** é necessário clonar o repositório do Showdown, correr `node build` nem iniciar o servidor. O código importa apenas a biblioteca:

- `pokemon-showdown` para `BattleStream`, `getPlayerStreams`, `Dex`, `Teams`, `TeamValidator` e `PRNG`;
- `pokemon-showdown/sim/tools/random-player-ai` para o `RandomPlayerAI`.

Para instalar o Showdown, ou reparar uma instalação incompleta:

```powershell
npm install pokemon-showdown@0.11.11
```

Se `node_modules/pokemon-showdown` estiver em falta, corre `npm ci` antes de `npm run experiments:run-all`.

## Verificação rápida

Para ver o plano de execução sem correr nenhuma batalha:

```powershell
npm run experiments:run-all -- -DryRun
```

Para um teste curto do harness (não alimenta a análise principal, porque escreve em `results/demo`):

```powershell
npm run experiments:demo
```

## Experiência completa

### Configuração usada no relatório

Os valores por omissão de `test/experiments.ts` já correspondem à configuração final:

| Parâmetro | Valor |
|---|---:|
| `pop` | 24 |
| `gens` | 8 |
| `k` (batalhas por adversário) | 4 |
| `seed` | 1 |
| `reps` | 10 |
| `cooldown` | 15 s |
| `warmup` | 1 |
| `validate` | 0 |
| `order` | `interleaved` |
| `order-seed` | 1 |

Cada run executa `24 × 8 × 4 = 768` batalhas. A matriz completa tem **58 pontos** e **580 runs** (10 repetições por ponto). Os seeds das batalhas dependem apenas de `(seed base, geração, adversário, índice da batalha)`, pelo que todos os runs jogam exatamente as mesmas batalhas; só muda o escalonador.

### Comando principal

```powershell
npm run experiments:run-all
```

Este comando executa, uma matriz de cada vez:

| Etapa | Máscara | Threads | Pontos | Runs |
|---|---|---:|---:|---:|
| `expAll` | todas as 16 CPUs lógicas | 1, 2, 4, 6, 8, 10, 12, 16 | 17 | 170 |
| `expP` | 6 P-cores com SMT (12 CPUs) | 1, 2, 4, 6, 8, 10, 12 | 15 | 150 |
| `expP1` | 6 P-cores, 1 CPU lógica por core | 1, 2, 4, 6, 8, 12 | 13 | 130 |
| `expE` | 4 E-cores | 1, 2, 4, 8 | 9 | 90 |
| `expSMT` | 2 irmãos SMT de um P-core | 2 | 2 | 20 |
| `expNOSMT` | 2 P-cores físicos distintos | 2 | 2 | 20 |

Em cada matriz, `seq` só corre com 1 thread; `fixed` e `steal` correm com todas as contagens indicadas.

O progresso e os erros são registados em `results/run-all.log`. Os dados ficam em:

```text
results/exp/<máscara>/manifest.csv
results/exp/<máscara>/<scheduler>-t<threads>-s<seed>-r<rep>.json
```

### Correr apenas parte da matriz

```powershell
npm run experiments:run-all -- -Only expAll,expP
npm run experiments:run-all -- -Only expAll,expP -GapSeconds 0
```

Também é possível correr cada matriz diretamente:

```powershell
npm run experiments:expAll
npm run experiments:expP
npm run experiments:expP1
npm run experiments:expE
npm run experiments:expSMT
npm run experiments:expNOSMT
```

Para usar outro diretório de saída, chama o harness diretamente:

```powershell
npx tsx test/experiments.ts `
  --schedulers seq,fixed,steal `
  --threads 1,2,4,6,8,10,12,16 `
  --reps 10 `
  --affinity all `
  --out results/exp_rerun
```

Os parâmetros `pop`, `gens`, `k`, `seed`, `warmup`, `validate`, `cooldown` e `order` podem ser passados explicitamente; os defaults são os da tabela acima.

### O que esperar

- **Duração:** cerca de 4--5 horas nesta máquina, incluindo os 15 s de arrefecimento entre runs.
- **Retoma:** não há retoma automática. Se interromperes uma matriz, ela recomeça do início e o respetivo `manifest.csv` é reescrito.
- **Sobrescrita:** repetir a experiência escreve novamente em `results/exp` e substitui manifestos/JSON com o mesmo nome. Guarda uma cópia se quiseres preservar os dados atuais.
- **Térmica:** corre com o portátil ligado à corrente e com o perfil de energia "Best performance"; fecha outras aplicações. Mesmo assim, as primeiras execuções são mais rápidas (7.7--36% no relatório), e a ordem intercalada serve para distribuir essa deriva pelos escalonadores.

## Análise

Com os dados em `results/exp`, corre:

```powershell
npm run analyze
```

O script lê `results/exp/*/manifest.csv` e os JSON de cada run, e escreve em `results/analysis`:

| Ficheiro | Conteúdo |
|---|---|
| `runs.csv` | uma linha por run, com tempos e métricas extraídas do JSON |
| `summary.csv` | medianas, IC 95% bootstrap, speedup em relação ao `seq t=1` da mesma máscara e eficiência |
| `compare_fixed_steal.csv` | razão direta `fixed/steal`, IC bootstrap e vantagem do steal |
| `battle_cost.csv` | custo por batalha em função das threads |

No terminal, o script imprime ainda:

- o teste principal de H1 por sobreposição dos IC de speedup;
- a comparação direta `fixed/steal` (complemento);
- as comparações SMT vs. NOSMT;
- P vs. P1;
- utilização dos workers;
- custo por batalha.

Notas importantes:

- `battle_cost_ms` é a **mediana de `taskStats.median`**, isto é, o custo real de uma batalha. Não confundir com `run_ms / total_battles`, que é a inversa do throughput e desce com as threads.
- O critério principal de H1 é a sobreposição dos IC de speedup; o rácio direto `fixed/steal` é um complemento.
- O `analyze.py` calcula medianas, IC bootstrap e rácios, mas **não** calcula Mann--Whitney, Cliff's δ, a correção de Holm nem o bootstrap da diferença usado em H2. Esses valores do relatório foram obtidos à parte a partir de `runs.csv`: para a Tabela 1, aplica Mann--Whitney bilateral a `run_ms` de `fixed` vs. `steal`, calcula o δ de Cliff e corrige os 25 valores com Holm; para H2, calcula `R = T(t)/T(6)` por scheduler e faz bootstrap da diferença `R_fixed - R_steal`.
- Se usares outro diretório de resultados (por exemplo `results/exp_rerun`), altera `EXPERIMENTS` em `test/analyze.py` ou copia os dados para `results/exp`.
- Num clone Git, o `.gitignore` ignora `*.json`; confirma que os JSON por run existem em `results/exp` antes de `npm run analyze`. Se faltarem, corre a experiência ou copia-os para lá.

## Figuras

Depois da análise:

```powershell
npm run figures
```

O script lê `results/analysis/runs.csv` e escreve seis PDF em `results/figures`:

```text
fig01_runtime_all.pdf
fig02_speedup_all.pdf
fig03_battle_cost_all.pdf
fig04_utilization_all.pdf
fig05_speedup_masks.pdf
fig06_smt_vs_nosmt.pdf
```

A figura `fig05` é 2×2 e deve ser incluída no LaTeX com `figure*`.

## Relatório (opcional)

```powershell
cd docs
pdflatex -interaction=nonstopmode FinalReport.tex
bibtex FinalReport
pdflatex -interaction=nonstopmode FinalReport.tex
pdflatex -interaction=nonstopmode FinalReport.tex
```

O resultado é `docs/FinalReport.pdf`. Se tiveres `latexmk` disponível, podes usar `latexmk -pdf FinalReport.tex`; nesta instalação de MiKTeX o `latexmk` não funciona por falta de Perl, pelo que o fluxo acima é o mais fiável.

## Estrutura dos resultados

```text
results/
  exp/
    all/       manifest.csv + um JSON por run
    P/
    P1/
    E/
    SMT/
    NOSMT/
  analysis/
    runs.csv
    summary.csv
    compare_fixed_steal.csv
    battle_cost.csv
  figures/
    fig01_runtime_all.pdf
    ...
```

`results/exp` é a fonte primária dos dados e não deve ser apagado: a análise e as figuras podem ser regeneradas a partir dele sem repetir a experiência.

## Reprodutibilidade e limitações

- **Máquina diferente:** os aliases `P`, `E`, `P1`, `SMT` e `NOSMT` em `test/experiments.ts` assumem 16 CPUs lógicas e a topologia do i7-13620H. Noutra máquina, ajusta `AFFINITY_ALIASES` ou passa uma máscara hexadecimal em `--affinity`.
- **Afinidade:** o Node não fixa threads individuais; a máscara restringe o processo inteiro (master, workers e threads auxiliares do V8).
- **Linux:** a afinidade por run usa `taskset`; o script `run-all.ps1` é PowerShell, pelo que em Linux deves correr as matrizes individuais (`npm run experiments:expAll`, etc.) em vez de `run-all.ps1`.
- **Carga de trabalho:** o relatório assume `24 × 8 × 4 = 768` batalhas por run. Se alterares `pop`, `gens` ou `k`, os números de batalhas e os tempos deixam de ser diretamente comparáveis aos do relatório.
- **Variabilidade:** as 10 repetições medem ruído de timing, não variabilidade da carga. A conclusão principal é sobre esta máquina, este workload e esta distribuição de custos por batalha.
