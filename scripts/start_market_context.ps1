$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo ".venv\Scripts\python.exe"
$archive = Join-Path $repo "reports_output\market-context\archive.sqlite3"

if (-not (Test-Path -LiteralPath $python)) {
    throw "The repository virtual environment is missing. Follow the setup steps in README.md."
}
if (-not $env:QUANT_RESEARCH_DB -and (Test-Path -LiteralPath $archive -PathType Leaf)) {
    $env:QUANT_RESEARCH_DB = $archive
}

Push-Location -LiteralPath $repo
try {
    Write-Host "Market Context Monitor: http://127.0.0.1:8000/market-context"
    & $python -m uvicorn ui.app:app --host 127.0.0.1 --port 8000
} finally {
    Pop-Location
}
