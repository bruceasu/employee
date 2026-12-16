$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

# Install dependencies
if (-not (Test-Path "node_modules/@earendil-works/pi-agent-core/package.json")) {
    npm.cmd install --ignore-scripts
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# Start worker
npm.cmd start -- worker --local-defaults @args
exit $LASTEXITCODE
