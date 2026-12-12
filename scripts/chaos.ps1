# Bring up core + services, then break Kafka, scoring and Redis one at a time (tests/chaos).
# Needs models: python -m ml.export_models --out models (done automatically if missing).
param([switch]$Down)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Test-Path models\gbm.joblib)) { & .\.venv\Scripts\python.exe -m ml.export_models --out models }
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts\smoke.ps1
if ($LASTEXITCODE -ne 0) { throw "smoke test failed; not running chaos tests" }
$env:RISKAURA_CHAOS = "1"
& .\.venv\Scripts\python.exe -m pytest tests/chaos -v -s -p no:cacheprovider
$code = $LASTEXITCODE
if ($Down) { docker compose --profile core --profile services down }
exit $code
