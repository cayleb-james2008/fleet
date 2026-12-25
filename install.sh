#!/usr/bin/env bash
set -euo pipefail

DEST="${HOME}/.gemini/config/plugins/fleet"
BIN_DIR="${HOME}/.local/bin"
DEST_EXPLICIT=0
ALL_HARNESSES=0
SKIP_HARNESSES=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dest)
      [[ $# -ge 2 ]] || { echo "error: --dest requires a directory path" >&2; exit 2; }
      DEST="$2"
      DEST_EXPLICIT=1
      shift 2
      ;;
    --bin-dir)
      [[ $# -ge 2 ]] || { echo "error: --bin-dir requires a directory path" >&2; exit 2; }
      BIN_DIR="$2"
      shift 2
      ;;
    --all-harnesses)
      ALL_HARNESSES=1
      shift
      ;;
    --skip-harnesses)
      SKIP_HARNESSES=1
      shift
      ;;
    -h|--help)
      cat <<'EOF'
Usage: ./install.sh [--dest <dir>] [--bin-dir <dir>] [--all-harnesses] [--skip-harnesses]

Installs the Fleet plugin bundle (plugin.json, hooks.json, assets/, skills/, rules/, and
sidecars/fleet_pane/) atomically into Antigravity's plugins root, links the
shared fleet skill across OpenCode, Claude Code, and .agents when
present, and installs the standalone `fleet` and `fleet-ui` launchers.

Defaults:
  --dest ~/.gemini/config/plugins/fleet
  --bin-dir ~/.local/bin
EOF
      exit 0
      ;;
    *)
      echo "error: unknown option '$1'" >&2
      exit 2
      ;;
  esac
done

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST_INDEX="${SRC_DIR}/sidecars/fleet_pane/dist/index.html"

if [[ ! -f "${DIST_INDEX}" ]]; then
  if command -v npm >/dev/null 2>&1 && [[ -d "${SRC_DIR}/frontend" ]]; then
    echo "[fleet] sidecar UI dist missing; building frontend..."
    (cd "${SRC_DIR}/frontend" && npm run build)
  else
    echo "error: missing ${DIST_INDEX} and npm build is unavailable" >&2
    exit 1
  fi
fi

mkdir -p "$(dirname "${DEST}")"
STAGE_DIR="$(mktemp -d "$(dirname "${DEST}")/.fleet-install.XXXXXX")"
chmod 755 "${STAGE_DIR}"
cleanup() {
  rm -rf "${STAGE_DIR}"
}
trap cleanup EXIT

cp "${SRC_DIR}/plugin.json" "${STAGE_DIR}/plugin.json"
cp "${SRC_DIR}/hooks.json" "${STAGE_DIR}/hooks.json"
cp "${SRC_DIR}/CORE.md" "${STAGE_DIR}/CORE.md"
cp "${SRC_DIR}/harness.py" "${STAGE_DIR}/harness.py"
[[ -f "${SRC_DIR}/INSTALL.md" ]] && cp "${SRC_DIR}/INSTALL.md" "${STAGE_DIR}/INSTALL.md"
cp "${SRC_DIR}/THIRD-PARTY-NOTICES.md" "${STAGE_DIR}/THIRD-PARTY-NOTICES.md"
cp "${SRC_DIR}/mcp.json" "${STAGE_DIR}/mcp.json"
cp "${SRC_DIR}/.mcp.json" "${STAGE_DIR}/.mcp.json"
cp "${SRC_DIR}/mcp_config.json" "${STAGE_DIR}/mcp_config.json"
cp -R "${SRC_DIR}/.claude-plugin" "${STAGE_DIR}/.claude-plugin"
cp -R "${SRC_DIR}/.codex-plugin" "${STAGE_DIR}/.codex-plugin"
cp -R "${SRC_DIR}/licenses" "${STAGE_DIR}/licenses"
cp -R "${SRC_DIR}/agents" "${STAGE_DIR}/agents"
cp -R "${SRC_DIR}/agent-shell" "${STAGE_DIR}/agent-shell"
cp -R "${SRC_DIR}/harness_runtime" "${STAGE_DIR}/harness_runtime"
rm -rf "${STAGE_DIR}/harness_runtime/__pycache__"
cp -R "${SRC_DIR}/scripts" "${STAGE_DIR}/scripts"
rm -rf "${STAGE_DIR}/scripts/__pycache__"
cp -R "${SRC_DIR}/assets" "${STAGE_DIR}/assets"
cp -R "${SRC_DIR}/skills" "${STAGE_DIR}/skills"
cp -R "${SRC_DIR}/rules" "${STAGE_DIR}/rules"

mkdir -p "${STAGE_DIR}/sidecars/fleet_pane"
cp "${SRC_DIR}/sidecars/fleet_pane/package.json" "${STAGE_DIR}/sidecars/fleet_pane/package.json"
cp "${SRC_DIR}/sidecars/fleet_pane/sidecar.json" "${STAGE_DIR}/sidecars/fleet_pane/sidecar.json"
cp "${SRC_DIR}/sidecars/fleet_pane/main.mjs" "${STAGE_DIR}/sidecars/fleet_pane/main.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/server_core.mjs" "${STAGE_DIR}/sidecars/fleet_pane/server_core.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/security_headers.mjs" "${STAGE_DIR}/sidecars/fleet_pane/security_headers.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/viewer_signal.mjs" "${STAGE_DIR}/sidecars/fleet_pane/viewer_signal.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/channels.mjs" "${STAGE_DIR}/sidecars/fleet_pane/channels.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/git_probe.mjs" "${STAGE_DIR}/sidecars/fleet_pane/git_probe.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/swarm_store.mjs" "${STAGE_DIR}/sidecars/fleet_pane/swarm_store.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/harness_store.mjs" "${STAGE_DIR}/sidecars/fleet_pane/harness_store.mjs"
cp "${SRC_DIR}/sidecars/fleet_pane/swarm_upstream_baseline.json" "${STAGE_DIR}/sidecars/fleet_pane/swarm_upstream_baseline.json"
cp -R "${SRC_DIR}/sidecars/fleet_pane/dist" "${STAGE_DIR}/sidecars/fleet_pane/dist"

BACKUP_DIR=""
if [[ -e "${DEST}" ]]; then
  BACKUP_DIR="$(dirname "${DEST}")/.fleet-backup.$$.$RANDOM"
  mv "${DEST}" "${BACKUP_DIR}"
fi

if mv "${STAGE_DIR}" "${DEST}"; then
  [[ -n "${BACKUP_DIR}" ]] && rm -rf "${BACKUP_DIR}"
else
  if [[ -n "${BACKUP_DIR}" && -e "${BACKUP_DIR}" ]]; then
    mv "${BACKUP_DIR}" "${DEST}" || true
  fi
  exit 1
fi

echo "Installed Fleet plugin to: ${DEST}"

SYNCED_SKILLS=()
if [[ "${SKIP_HARNESSES}" -eq 0 && ( "${ALL_HARNESSES}" -eq 1 || "${DEST_EXPLICIT}" -eq 0 ) ]]; then
  DEST_ABS="$(cd "${DEST}" && pwd)"
  SKILL_SRC="${DEST_ABS}/skills/fleet"

  HARNESS_SKILL_DIRS=(
    "${HOME}/.agents/skills"
    "${HOME}/.config/opencode/skills"
    "${HOME}/.claude/skills"
    "${HOME}/.hermes/skills"
  )

  for sdir in "${HARNESS_SKILL_DIRS[@]}"; do
    if [[ -d "${sdir}" ]]; then
      target="${sdir}/fleet"
      if [[ -L "${target}" ]]; then
        rm -f "${target}"
      elif [[ -d "${target}" ]]; then
        rm -rf "${target}"
      fi
      ln -s "${SKILL_SRC}" "${target}"
      SYNCED_SKILLS+=("${target}")
    fi
  done

  mkdir -p "${BIN_DIR}"
  LAUNCHER="${BIN_DIR}/fleet-ui"
  cat > "${LAUNCHER}" <<EOF
#!/usr/bin/env sh
set -eu
FLEET_MAIN="${DEST_ABS}/sidecars/fleet_pane/main.mjs"
if [ ! -f "\$FLEET_MAIN" ]; then
  echo "error: Fleet sidecar entrypoint missing at \$FLEET_MAIN" >&2
  exit 1
fi
exec node "\$FLEET_MAIN" --standalone "\$@"
EOF
  chmod 755 "${LAUNCHER}"
  echo "Installed standalone UI launcher: ${LAUNCHER}"

  FLEET_CLI="${BIN_DIR}/fleet"
  cat > "${FLEET_CLI}" <<EOF
#!/usr/bin/env sh
set -eu
FLEET_HARNESS="${DEST_ABS}/harness.py"
if [ ! -f "\$FLEET_HARNESS" ]; then
  echo "error: Fleet harness entrypoint missing at \$FLEET_HARNESS" >&2
  exit 1
fi
exec python3 "\$FLEET_HARNESS" "\$@"
EOF
  chmod 755 "${FLEET_CLI}"
  echo "Installed Fleet CLI launcher: ${FLEET_CLI}"
  if [[ ${#SYNCED_SKILLS[@]} -gt 0 ]]; then
    echo "Synced Fleet skill to: ${SYNCED_SKILLS[*]}"
  fi
fi

echo "Open Antigravity Customizations to manage [Fleet](customization://fleet) or toggle [Fleet](sidecar://fleet/fleet_pane/)."
