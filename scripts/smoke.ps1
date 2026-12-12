# Bring up the core + services profiles, wait for health, run the integration smoke test.
# Usage: powershell -File scripts\smoke.ps1 [-Down]   (-Down stops the stack afterwards)
param([switch]$Down)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
# schema-registry (1.4 GB image) is skipped: the services exchange JSON over Kafka directly
$svc = "kafka", "kafka-init", "postgres", "redis", "gateway", "feature", "scoring", "case", "realtime", "attack"
if (-not (Test-Path models\gbm.joblib)) {
    & .\.venv\Scripts\python.exe -m ml.export_models --out models
    if ($LASTEXITCODE -ne 0) { throw "model export failed" }
}
# Build one service image first so the other four reuse its dependency layer; retry for flaky networks.
foreach ($try in 1..3) {
    docker compose --profile services build gateway scoring
    if ($LASTEXITCODE -eq 0) { break }
    if ($try -eq 3) { throw "image build failed" }
    Start-Sleep -Seconds 10
}
foreach ($try in 1..3) {
    docker compose --profile core --profile services up -d --build @svc
    if ($LASTEXITCODE -eq 0) { break }
    if ($try -eq 3) { throw "compose up failed" }
    Start-Sleep -Seconds 10
}
$deadline = (Get-Date).AddMinutes(4)
foreach ($u in "http://localhost:8000/healthz", "http://localhost:8002/healthz", "http://localhost:8001/metrics") {
    while ($true) {
        try { Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 3 | Out-Null; break } catch {
            if ((Get-Date) -gt $deadline) { docker compose --profile core --profile services ps; throw "timeout waiting for $u" }
            Start-Sleep -Seconds 3
        }
    }
}
$env:RISKAURA_INTEGRATION = "1"
& .\.venv\Scripts\python.exe -m pytest -m integration tests/integration -v -p no:cacheprovider
$code = $LASTEXITCODE
if ($Down) { docker compose --profile core --profile services down }
exit $code
