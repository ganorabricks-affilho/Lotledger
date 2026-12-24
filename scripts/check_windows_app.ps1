# Starts dist\Ganorabricks.exe and checks that its window and pages come up.
# Meant for CI: it uses the real app data folder of the current user.
$ErrorActionPreference = "Stop"
$exe = Join-Path $PSScriptRoot "..\dist\Ganorabricks.exe"
$data = Join-Path $env:LOCALAPPDATA "Ganorabricks"
$portFile = Join-Path $data "port"

Start-Process $exe
try {
    for ($i = 0; $i -lt 90 -and -not (Test-Path $portFile); $i++) { Start-Sleep 1 }
    if (-not (Test-Path $portFile)) { throw "The app did not start its server." }
    $port = (Get-Content $portFile -Raw).Trim()
    foreach ($path in "/", "/pnl", "/lots", "/sales", "/profit", "/inventory", "/inventory/drawers", "/forge", "/settings", "/static/style.css") {
        $response = Invoke-WebRequest "http://127.0.0.1:$port$path" -UseBasicParsing
        Write-Host "$($response.StatusCode) $path"
    }
    $window = $null
    for ($i = 0; $i -lt 30 -and -not $window; $i++) {
        Start-Sleep 1
        $window = Get-Process Ganorabricks -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq "Ganorabricks" }
    }
    if (-not $window) { throw "The app window did not open." }
    # The window's own page load shows up as a browser request in the log.
    Start-Sleep 5
    if (-not (Select-String -Path (Join-Path $data "app.log") -Pattern "GET /static/forms.js" -Quiet)) {
        throw "The window opened but did not load the page."
    }
    Write-Host "Window opened and loaded the home page."
}
finally {
    $log = Join-Path $data "app.log"
    if (Test-Path $log) { Get-Content $log }
    Get-Process Ganorabricks -ErrorAction SilentlyContinue | Stop-Process -Force
}
