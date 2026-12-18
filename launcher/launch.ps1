# AutoQA Studio launcher for Windows.
# First run: installs a private Python, the app's packages and a browser (a few minutes).
# Every run: starts AutoQA Studio and the demo app, then opens the browser.
# Nothing is installed system-wide. Everything lives in %USERPROFILE%\.specpilot.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$AppDir = Split-Path -Parent $PSScriptRoot
$SpHome = if ($env:SPECPILOT_HOME) { $env:SPECPILOT_HOME } else { Join-Path $env:USERPROFILE '.specpilot' }
$Logs = Join-Path $SpHome 'logs'
New-Item -ItemType Directory -Force -Path (Join-Path $SpHome 'bin'), $Logs | Out-Null

function Say($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Fail($m) {
  Write-Host "`nAutoQA Studio could not start: $m" -ForegroundColor Red
  Write-Host "Logs are in $Logs"
  Read-Host "`nPress Enter to close this window" | Out-Null
  exit 1
}
function Healthy($port) {
  try { (Invoke-RestMethod -Uri "http://localhost:$port/api/health" -TimeoutSec 2).ok -eq $true } catch { $false }
}
function PortFree($port) {
  $c = New-Object System.Net.Sockets.TcpClient
  try { $c.Connect('127.0.0.1', $port); $c.Close(); $false } catch { $true }
}

Write-Host "AutoQA Studio`n---------"
$Ports = 8000, 8010, 8011, 8012, 8013

foreach ($p in $Ports) {
  if (Healthy $p) {
    Say "AutoQA Studio is already running. Opening http://localhost:$p"
    Start-Process "http://localhost:$p"
    exit 0
  }
}

# 1. Python manager (uv). It downloads its own Python, so no Python install is needed.
$Uv = Join-Path $SpHome 'bin\uv.exe'
if (-not (Test-Path $Uv)) {
  $found = Get-Command uv -ErrorAction SilentlyContinue
  if ($found) { $Uv = $found.Source } else {
    Say 'First run: installing the Python manager'
    try {
      $env:UV_INSTALL_DIR = Join-Path $SpHome 'bin'
      $env:UV_NO_MODIFY_PATH = '1'
      $env:INSTALLER_NO_MODIFY_PATH = '1'
      Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression *> (Join-Path $Logs 'install-uv.log')
    } catch { Fail 'could not download the Python manager. Check your internet connection.' }
    if (-not (Test-Path $Uv)) { Fail 'the Python manager did not install.' }
  }
}

# 2. Python and AutoQA Studio packages. Reinstalled only when requirements change.
$Venv = Join-Path $SpHome 'venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$Req = Join-Path $AppDir 'backend\requirements.txt'
$Hash = (Get-FileHash $Req -Algorithm SHA256).Hash.Substring(0, 12)
$Stamp = Join-Path $Venv ".installed-$Hash"
if (-not (Test-Path $Stamp)) {
  Say 'Installing AutoQA Studio. The first run takes a few minutes.'
  $log = Join-Path $Logs 'install.log'
  if (-not (Test-Path $Py)) {
    & $Uv venv --python '>=3.11,<3.14' $Venv *> $log
    if ($LASTEXITCODE -ne 0) { Fail 'could not set up Python.' }
  }
  $env:VIRTUAL_ENV = $Venv
  & $Uv pip install -r $Req pytest pytest-playwright selenium requests python-dotenv *>> $log
  if ($LASTEXITCODE -ne 0) { Fail 'could not install the packages.' }
  Remove-Item (Join-Path $Venv '.installed-*') -ErrorAction SilentlyContinue
  New-Item -ItemType File -Path $Stamp | Out-Null
}

# 3. Browser for exploration and test runs. Use Chrome or Edge when installed.
$candidates = @(
  "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
  "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
  "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
  "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
  "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe"
)
$browser = $candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if ($browser) { $env:SPECPILOT_BROWSER_PATH = $browser }
elseif (-not (Test-Path (Join-Path $SpHome '.browser-installed'))) {
  Say 'Installing a browser for testing (first run only)'
  & $Py -m playwright install chromium *> (Join-Path $Logs 'install-browser.log')
  if ($LASTEXITCODE -eq 0) { New-Item -ItemType File -Path (Join-Path $SpHome '.browser-installed') | Out-Null }
  else { Write-Host 'The browser download failed. Exploration and UI test runs need Chrome or a retry later.' }
}

# 4. Web app. The release already contains it, so Node is only needed when building from source.
if (-not (Test-Path (Join-Path $AppDir 'frontend\dist\index.html'))) {
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Fail 'the web app is not built and Node.js is not installed. Download the release zip, which includes it.' }
  Say 'Building the web app'
  Push-Location (Join-Path $AppDir 'frontend')
  cmd /c "npm install && npm run build" *> (Join-Path $Logs 'build-web.log')
  $ok = $LASTEXITCODE -eq 0
  Pop-Location
  if (-not $ok) { Fail 'could not build the web app.' }
}

# 5. Start AutoQA Studio on the first free port, and the demo app on 8001.
$Port = $Ports | Where-Object { PortFree $_ } | Select-Object -First 1
if (-not $Port) { Fail 'ports 8000 and 8010 to 8013 are all in use.' }
$Url = "http://localhost:$Port"
$env:SPECPILOT_DATA_DIR = Join-Path $SpHome 'data'
$env:SPECPILOT_PUBLIC_URL = $Url
if (-not $env:SPECPILOT_ALLOW_LOCAL_REPOS) { $env:SPECPILOT_ALLOW_LOCAL_REPOS = '1' }

$demo = $null
if (PortFree 8001) {
  $demo = Start-Process -FilePath $Py -ArgumentList '-m', 'uvicorn', 'app:app', '--port', '8001' -WorkingDirectory (Join-Path $AppDir 'demo\acme_motor') `
    -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $Logs 'demo-app.log') -RedirectStandardError (Join-Path $Logs 'demo-app.err.log')
}
$sp = Start-Process -FilePath $Py -ArgumentList '-m', 'uvicorn', 'specpilot.main:app', '--port', "$Port" -WorkingDirectory (Join-Path $AppDir 'backend') `
  -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $Logs 'specpilot.log') -RedirectStandardError (Join-Path $Logs 'specpilot.err.log')

try {
  Say 'Starting AutoQA Studio'
  $up = $false
  for ($i = 0; $i -lt 60; $i++) {
    if (Healthy $Port) { $up = $true; break }
    if ($sp.HasExited) { break }
    Start-Sleep -Seconds 1
  }
  if (-not $up) { Fail 'the server did not start. See specpilot.err.log.' }
  Start-Process $Url
  Write-Host ""
  Write-Host "AutoQA Studio is running at $Url" -ForegroundColor Green
  Write-Host "Demo insurance app: http://localhost:8001 (user demo, password demo-pass-123)"
  Write-Host "Demo files to upload: $(Join-Path $AppDir 'demo\docs')"
  Write-Host "Demo dev repo URL: file:///$((Join-Path $AppDir 'demo\acme_motor') -replace '\\','/')"
  Write-Host "Your data is kept in $(Join-Path $SpHome 'data')"
  Write-Host ""
  Write-Host "Keep this window open while you use AutoQA Studio. Press Ctrl+C or close it to stop AutoQA Studio."
  Wait-Process -Id $sp.Id
} finally {
  foreach ($p in @($sp, $demo)) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } }
}
