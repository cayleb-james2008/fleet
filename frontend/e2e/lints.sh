#!/usr/bin/env bash
# lints.sh <url> <outdir>: optional external UI lint & probe checks when installed locally.
set -uo pipefail
U="${1:?url}"
G="${2:?outdir}"
export BROWSER="${BROWSER:-${E2E_CHROME:-}}"

TOOLS_ROOT="${FLEET_UI_TOOLS_ROOT:-$HOME/.skill-library/packs/frontend-tools}"
DETECT_SCRIPT="${UI_DETECT:-$TOOLS_ROOT/unslop-anything/scripts/detect.js}"
UI_AUDIT_SCRIPT="${UI_AUDIT:-}"
PROBE_SCRIPT="${UI_PROBE:-$HOME/.agents/skills/ultra-design/kit/probe.mjs}"

have() {
  local f="${1:-}" name="${2:-$1}"
  [ -n "$f" ] && [ -e "$f" ] || { echo "skip $name (not installed locally)"; return 1; }
}

mkdir -p "$G/src" "$G/src/components"
cp -f src/*.ts src/*.tsx src/*.css "$G/src/" 2>/dev/null || true
cp -f src/components/*.tsx "$G/src/components/" 2>/dev/null || true
sed 's|<body[^>]*>|&<main id="root"></main>|' ../sidecars/fleet_pane/dist/index.html > "$G/index.html"

have "$DETECT_SCRIPT" detect.js && timeout 30 node "$DETECT_SCRIPT" src > "$G/detect.json" 2>/dev/null || true
have "$UI_AUDIT_SCRIPT" ui-audit && timeout 300 node "$UI_AUDIT_SCRIPT" "$G/index.html" --url "$U" --scope app --render --json > "$G/ui-audit.json" 2>/dev/null || true
have "$PROBE_SCRIPT" probe.mjs && NODE_PATH="$PWD/node_modules" timeout 60 node "$PROBE_SCRIPT" --url "$U" --out "$G/probe.json" 2>/dev/null || true
exit 0
