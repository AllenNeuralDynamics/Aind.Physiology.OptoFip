$ErrorActionPreference = "Stop"

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        throw "Install uv first: https://docs.astral.sh/uv/getting-started/installation/"
    }
    & uv sync --locked
    if ($LASTEXITCODE -ne 0) {
        throw "Python environment synchronization failed (exit code $LASTEXITCODE)."
    }
    & .\.bonsai\setup.ps1
}
finally {
    Pop-Location
}
