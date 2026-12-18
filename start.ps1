# Start AutoQA Studio on Windows: http://localhost:8000. Add -Demo to also start the demo app on :8001.
param([switch]$Demo)
Set-Location $PSScriptRoot
if (-not (Test-Path .venv)) { python -m venv .venv }
. .\.venv\Scripts\Activate.ps1
pip install -q -r backend\requirements.txt pytest pytest-playwright selenium requests python-dotenv
python -m playwright install chromium
if (-not (Test-Path frontend\dist)) { Push-Location frontend; npm install; npm run build; Pop-Location }
if ($Demo) {
  Start-Process -NoNewWindow -FilePath uvicorn -ArgumentList "app:app","--port","8001" -WorkingDirectory demo\acme_motor
  Write-Host "Demo insurance app: http://localhost:8001 (user demo, password demo-pass-123)"
}
if (-not $env:SPECPILOT_ALLOW_LOCAL_REPOS) { $env:SPECPILOT_ALLOW_LOCAL_REPOS = "1" }
Set-Location backend
Write-Host "AutoQA Studio: http://localhost:8000"
uvicorn specpilot.main:app --port 8000
