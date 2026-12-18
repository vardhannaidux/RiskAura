# Run the Playwright suite (dashboard/e2e) against the running stack and the dashboard dev server.
# Demo passwords are read from .deploy/public.env, so they never appear on the command line or in tests.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$envFile = ".deploy\public.env"
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile) {
        if ($line -match '^RISKAURA_DEV_PASSWORD=(.*)$') { $env:RISKAURA_E2E_PASSWORD = $Matches[1] }
        if ($line -match '^RISKAURA_VIEWER_PASSWORD=(.*)$') { $env:RISKAURA_E2E_VIEWER_PASSWORD = $Matches[1] }
    }
}
$env:RISKAURA_E2E = "1"
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Get-Location) ".local\ms-playwright"
Set-Location dashboard\e2e
npx playwright test @args
exit $LASTEXITCODE
