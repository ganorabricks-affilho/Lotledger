# Builds dist\Ganorabricks.exe. Run on Windows.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed with exit code $LASTEXITCODE" }
}

$python = ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Invoke-Checked "python" @("-m", "venv", ".venv")
}
Invoke-Checked $python @("-m", "pip", "install", "-r", "requirements.txt", "-r", "requirements-windows.txt")
Invoke-Checked $python @("-m", "PyInstaller", "--noconfirm", "--clean", "packaging\Ganorabricks-windows.spec")
Write-Host "Built dist\Ganorabricks.exe"
