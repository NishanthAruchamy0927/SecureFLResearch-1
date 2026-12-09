#!/usr/bin/env bash
# Capture full-page screenshots of every dashboard page with headless Chrome/Edge.
# Requires the API on :8000 and `npm run preview` (port 4173) to be running.
# Usage: scripts/capture_ui_screenshots.sh [output_dir] [theme: dark|light]
set -euo pipefail
OUT="${1:-reports/ui_screenshots}"
THEME="${2:-dark}"
BROWSER="${BROWSER:-}"
if [[ -z "$BROWSER" ]]; then
  for candidate in \
    "/c/Program Files/Google/Chrome/Application/chrome.exe" \
    "/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
    "$(command -v google-chrome || true)" "$(command -v chromium || true)"; do
    if [[ -n "$candidate" && -x "$candidate" ]]; then BROWSER="$candidate"; break; fi
  done
fi
[[ -n "$BROWSER" ]] || { echo "No Chrome/Edge found; set BROWSER" >&2; exit 1; }
mkdir -p "$OUT"
PROFILE="$(mktemp -d)"
trap 'rm -rf "$PROFILE"' EXIT
to_native() { if command -v cygpath >/dev/null; then cygpath -w "$1"; else echo "$1"; fi; }
OUT_ABS="$(cd "$OUT" && pwd)"
i=1
for route in overview objectives architecture configuration simulation attacks comparison clients performance results provenance documentation; do
  file="$OUT_ABS/$(printf '%02d' "$i")_${route}_${THEME}.png"
  # The theme is read from localStorage; the ?theme query is honoured by App on first load.
  "$BROWSER" --headless=new --disable-gpu --no-first-run --hide-scrollbars \
    --user-data-dir="$(to_native "$PROFILE")" --window-size=1440,2400 --virtual-time-budget=25000 \
    --screenshot="$(to_native "$file")" "http://localhost:4173/?theme=${THEME}#/${route}" >/dev/null 2>&1
  echo "$file"
  i=$((i + 1))
done
