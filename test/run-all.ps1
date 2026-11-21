# Corre todas as matrizes de experiências, uma de cada vez, com log e paragem no 1.º erro.
#
#   npm run experiments:all-run
#   npm run experiments:all-run -- -Only expAll,expP
#   npm run experiments:all-run -- -DryRun
#
# Porquê PowerShell e não bash: nesta máquina `bash.exe` é o WSL, que não vê o node/tsx
# do Windows. Este script usa os npm scripts como fonte única dos parâmetros.

param(
  [string[]]$Only = @(),
  [int]$GapSeconds = 30,
  [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$env:NO_COLOR = '1'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
Set-Location (Join-Path $PSScriptRoot '..')

$logDir = Join-Path (Get-Location) 'results'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir 'run-all.log'

# Ordem: RQ1/RQ2 primeiro, depois os refinamentos de SMT. Se falhar algo, os dados
# principais já estão no disco (cada matriz grava o manifesto depois de cada run).
$stages = @(
  @{ name = 'expAll';   script = 'experiments:expAll' },
  @{ name = 'expP';     script = 'experiments:expP' },
  @{ name = 'expE';     script = 'experiments:expE' },
  @{ name = 'expP1';    script = 'experiments:expP1' },
  @{ name = 'expSMT';   script = 'experiments:expSMT' },
  @{ name = 'expNOSMT'; script = 'experiments:expNOSMT' }
)
# Aceita tanto -Only expE,expSMT como -Only expE -Only expSMT (o npm/cmd passa um só arg).
$Only = @($Only | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if ($Only.Count -gt 0) {
  $stages = @($stages | Where-Object { $Only -contains $_.name })
  if ($stages.Count -eq 0) { throw "-Only desconhecido: $($Only -join ', ')" }
}

function Write-Log([string]$msg) {
  $line = "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $msg"
  Write-Host $line
  Add-Content -Path $log -Value $line
}

Write-Log "INICIO: $($stages.name -join ', ')"
for ($i = 0; $i -lt $stages.Count; $i++) {
  $s = $stages[$i]
  if ($DryRun) {
    Write-Log "DRY-RUN $($s.name): npm run $($s.script)"
    continue
  }
  Write-Log "=== $($s.name): npm run $($s.script) ==="
  cmd /c "npm run $($s.script) 2>&1" | Tee-Object -FilePath $log -Append
  if ($LASTEXITCODE -ne 0) {
    throw "Falhou $($s.name) (código $LASTEXITCODE). Ver $log"
  }
  Write-Log "FIM $($s.name)"
  if ($GapSeconds -gt 0 -and $i -lt $stages.Count - 1) {
    Write-Log "pausa de $GapSeconds s entre matrizes"
    Start-Sleep -Seconds $GapSeconds
  }
}
Write-Log 'CONCLUIDO'
