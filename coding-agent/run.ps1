$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$dotenvAvailable = .\.venv\Scripts\python.exe -c "from importlib.util import find_spec; print(find_spec('dotenv') is not None)"
if ($dotenvAvailable -ne "True") {
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
.\.venv\Scripts\python.exe process_worker.py --local-defaults
exit $LASTEXITCODE
