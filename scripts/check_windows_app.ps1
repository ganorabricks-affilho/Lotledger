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
    # Only the window requests forms.js. The first WebView2 start can be slow.
    $loaded = $false
    for ($i = 0; $i -lt 45 -and -not $loaded; $i++) {
        Start-Sleep 1
        $loaded = Select-String -Path (Join-Path $data "app.log") -Pattern "GET /static/forms.js" -Quiet
    }
    if (-not $loaded) {
        Get-Process msedgewebview2, Ganorabricks -ErrorAction SilentlyContinue | Format-Table Id, ProcessName, MainWindowTitle | Out-Host
        Get-ItemProperty "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" -ErrorAction SilentlyContinue | Select-Object name, pv | Out-Host
        throw "The window opened but did not load the page."
    }
    Write-Host "Page loaded after about $i s."
    Write-Host "Window opened and loaded the home page."
}
finally {
    $log = Join-Path $data "app.log"
    if (Test-Path $log) { Get-Content $log }
    Get-Process Ganorabricks -ErrorAction SilentlyContinue | Stop-Process -Force
}
