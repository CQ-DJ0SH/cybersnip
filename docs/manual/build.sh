#!/bin/sh
# Builds the two PDF manuals from manual-en.html and manual-de.html with headless Chrome or Chromium.
set -eu
cd "$(dirname "$0")"
CHROME="${CHROME:-}"
for c in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" google-chrome chromium chromium-browser; do
    [ -n "$CHROME" ] && break
    if [ -x "$c" ] || command -v "$c" >/dev/null 2>&1; then CHROME="$c"; fi
done
[ -n "$CHROME" ] || { echo "Chrome or Chromium not found; set CHROME=/path/to/chrome" >&2; exit 1; }
PROFILE="$(mktemp -d)"
for pair in "manual-en.html:cybersnip-manual-en.pdf" "manual-de.html:cybersnip-handbuch-de.pdf"; do
    "$CHROME" --headless=new --disable-gpu --user-data-dir="$PROFILE" --no-pdf-header-footer \
        --generate-pdf-document-outline --virtual-time-budget=4000 \
        --print-to-pdf="../${pair#*:}" "file://$PWD/${pair%%:*}" >/dev/null 2>&1
    echo "docs/${pair#*:}"
done
rm -rf "$PROFILE"
