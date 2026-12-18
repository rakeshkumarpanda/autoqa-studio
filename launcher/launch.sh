#!/usr/bin/env bash
# AutoQA Studio launcher for macOS and Linux.
# First run: installs a private Python, the app's packages and a browser (a few minutes).
# Every run: starts AutoQA Studio and the demo app, then opens the browser.
# Nothing is installed system-wide. Everything lives in ~/.specpilot.
set -uo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SP_HOME="${SPECPILOT_HOME:-$HOME/.specpilot}"
LOGS="$SP_HOME/logs"
mkdir -p "$SP_HOME/bin" "$LOGS"

say() { printf '\n==> %s\n' "$1"; }
fail() {
  printf '\nAutoQA Studio could not start: %s\n' "$1"
  printf 'Logs are in %s\n' "$LOGS"
  printf '\nPress Enter to close this window.'
  read -r _
  exit 1
}
open_browser() {
  if command -v open >/dev/null 2>&1; then open "$1"
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$1" >/dev/null 2>&1 &
  else printf 'Open %s in your browser.\n' "$1"; fi
}
healthy() { curl -fsS --max-time 2 "http://localhost:$1/api/health" 2>/dev/null | grep -q '"ok":true'; }
port_free() { ! (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

echo "AutoQA Studio"
echo "---------"

# Already running: just open it.
for p in 8000 8010 8011 8012 8013; do
  if healthy "$p"; then
    say "AutoQA Studio is already running. Opening http://localhost:$p"
    open_browser "http://localhost:$p"
    exit 0
  fi
done

# 1. Python manager (uv). It downloads its own Python, so no Python install is needed.
UV="$(command -v uv || true)"
[ -x "$SP_HOME/bin/uv" ] && UV="$SP_HOME/bin/uv"
if [ -z "$UV" ]; then
  say "First run: installing the Python manager"
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$SP_HOME/bin" UV_NO_MODIFY_PATH=1 INSTALLER_NO_MODIFY_PATH=1 sh >"$LOGS/install-uv.log" 2>&1 \
    || fail "could not download the Python manager. Check your internet connection."
  UV="$SP_HOME/bin/uv"
fi

# 2. Python and AutoQA Studio packages. Reinstalled only when requirements change.
VENV="$SP_HOME/venv"
REQ="$APP_DIR/backend/requirements.txt"
STAMP="$VENV/.installed-$(cksum <"$REQ" | cut -d' ' -f1)"
if [ ! -f "$STAMP" ]; then
  say "Installing AutoQA Studio. The first run takes a few minutes."
  [ -x "$VENV/bin/python" ] || "$UV" venv --python ">=3.11,<3.14" "$VENV" >"$LOGS/install.log" 2>&1 || fail "could not set up Python."
  VIRTUAL_ENV="$VENV" "$UV" pip install -r "$REQ" pytest pytest-playwright selenium requests python-dotenv >>"$LOGS/install.log" 2>&1 \
    || fail "could not install the packages."
  rm -f "$VENV"/.installed-*
  touch "$STAMP"
fi
PY="$VENV/bin/python"

# 3. Browser for exploration and test runs. Use Google Chrome when it is installed.
for c in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" "$(command -v google-chrome 2>/dev/null)" "$(command -v chromium 2>/dev/null)"; do
  if [ -n "$c" ] && [ -x "$c" ]; then export SPECPILOT_BROWSER_PATH="$c"; break; fi
done
if [ -z "${SPECPILOT_BROWSER_PATH:-}" ] && [ ! -f "$SP_HOME/.browser-installed" ]; then
  say "Installing a browser for testing (first run only)"
  "$PY" -m playwright install chromium >"$LOGS/install-browser.log" 2>&1 && touch "$SP_HOME/.browser-installed" \
    || echo "The browser download failed. Exploration and UI test runs need Google Chrome or a retry later."
fi

# 4. Web app. The release already contains it, so Node is only needed when building from source.
if [ ! -f "$APP_DIR/frontend/dist/index.html" ]; then
  command -v npm >/dev/null 2>&1 || fail "the web app is not built and Node.js is not installed. Download the release zip, which includes it."
  say "Building the web app"
  (cd "$APP_DIR/frontend" && npm install && npm run build) >"$LOGS/build-web.log" 2>&1 || fail "could not build the web app."
fi

# 5. Start AutoQA Studio on the first free port, and the demo app on 8001.
PORT=""
for p in 8000 8010 8011 8012 8013; do port_free "$p" && { PORT="$p"; break; }; done
[ -n "$PORT" ] || fail "ports 8000 and 8010 to 8013 are all in use."
URL="http://localhost:$PORT"
export SPECPILOT_DATA_DIR="$SP_HOME/data" SPECPILOT_PUBLIC_URL="$URL" SPECPILOT_ALLOW_LOCAL_REPOS="${SPECPILOT_ALLOW_LOCAL_REPOS:-1}"

DEMO_PID=""
if port_free 8001; then
  (cd "$APP_DIR/demo/acme_motor" && exec "$PY" -m uvicorn app:app --port 8001) >"$LOGS/demo-app.log" 2>&1 &
  DEMO_PID=$!
fi
(cd "$APP_DIR/backend" && exec "$PY" -m uvicorn specpilot.main:app --port "$PORT") >"$LOGS/specpilot.log" 2>&1 &
SP_PID=$!
trap 'kill $SP_PID $DEMO_PID 2>/dev/null; exit 0' EXIT INT TERM HUP

say "Starting AutoQA Studio"
for _ in $(seq 1 60); do
  healthy "$PORT" && break
  kill -0 "$SP_PID" 2>/dev/null || fail "the server stopped while starting. See specpilot.log."
  sleep 1
done
healthy "$PORT" || fail "the server did not answer within 60 seconds."

open_browser "$URL"
cat <<MSG

AutoQA Studio is running at $URL
Demo insurance app: http://localhost:8001 (user demo, password demo-pass-123)
Demo files to upload: $APP_DIR/demo/docs
Demo dev repo URL: file://$APP_DIR/demo/acme_motor
Your data is kept in $SP_HOME/data

Keep this window open while you use AutoQA Studio. Close it to stop AutoQA Studio.
MSG
wait "$SP_PID"
