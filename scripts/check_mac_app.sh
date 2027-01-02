#!/bin/bash
# Unpacks a zipped Ganorabricks.app, starts it and checks that its window and pages come up.
# Meant for CI: it uses the real app data folder of the current user.
set -euo pipefail
zip="$1"
work="$(mktemp -d)"
data="$HOME/Library/Application Support/Ganorabricks"
log="$work/app.log"

if [[ -e "$data/lotledger.db" ]]; then
  echo "Lotledger data already exists here. This check is only for a clean machine."
  exit 1
fi

ditto -x -k "$zip" "$work"
app="$work/Ganorabricks.app"
codesign --verify --deep --strict "$app"
echo "Built for: $(lipo -archs "$app/Contents/MacOS/Ganorabricks")"

# The database holds API keys and these builds can be downloaded by others.
if find "$app" -name "*.db" | grep .; then
  echo "The app contains a database."
  exit 1
fi

finish() {
  cat "$log" 2>/dev/null || true
  pkill -f "$app/Contents/MacOS/Ganorabricks" || true
}
trap finish EXIT

touch "$log"
open --stdout "$log" --stderr "$log" "$app"
for _ in $(seq 90); do [[ -s "$data/port" ]] && break; sleep 1; done
[[ -s "$data/port" ]] || { echo "The app did not start its server."; exit 1; }
port="$(cat "$data/port")"

# Only the window requests forms.js, so this shows that it opened and loaded the page.
for _ in $(seq 60); do grep -q "GET /static/forms.js" "$log" && break; sleep 1; done
grep -q "GET /static/forms.js" "$log" || { echo "The window did not load the page."; exit 1; }
echo "Window opened and loaded the home page."

for path in / /pnl /lots /sales /profit /inventory /inventory/drawers /forge /settings /static/style.css; do
  curl -fsS -o /dev/null -w "%{http_code} $path\n" "http://127.0.0.1:$port$path"
done
