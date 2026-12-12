# Bring the stack up to date (smoke test), then run Locust at 100 / 500 / 1000 requests per second
# from a container on the Compose network (Windows port forwarding would dominate the latency otherwise).
param([int]$Seconds = 60, [string]$Rates = "100 500 1000")
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts\smoke.ps1
if ($LASTEXITCODE -ne 0) { throw "smoke test failed; not load testing a broken stack" }
New-Item -ItemType Directory -Force reports\load | Out-Null
foreach ($try in 1..3) {
    docker compose --profile load build loadgen
    if ($LASTEXITCODE -eq 0) { break }
    if ($try -eq 3) { throw "loadgen image build failed" }
}
docker compose --profile load run --rm loadgen --seconds $Seconds --rates $Rates.Split(" ")
exit $LASTEXITCODE
