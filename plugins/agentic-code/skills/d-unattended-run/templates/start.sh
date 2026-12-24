#!/usr/bin/env bash
# Runs unattended/run.py in a bubblewrap sandbox (Linux), so that a runner may use bypassPermissions.
# Usage: bash unattended/start.sh loop | run | plan | self-test
#
# Writable: this repository, the shared usage state, and the folders the CLIs write to while they run.
# Hidden: SSH keys, the GitHub login and the desktop session, so a session cannot push or leave the sandbox.
# Not covered: the network is open, the rest of the disk is readable, and a protected file that does not
# exist yet can be created (look for new .claude/, .agents/ or .mcp.json after the run).
set -euo pipefail

[ "$(uname -s)" = Linux ] && command -v bwrap >/dev/null || {
  echo "start.sh needs Linux and bubblewrap (bwrap); elsewhere use a container or a VM" >&2; exit 1; }

ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
HOME_REAL=$(cd "$HOME" && pwd -P)
GIT_COMMON=$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir)
SHARED=${XDG_STATE_HOME:-$HOME_REAL/.local/state}/agentic-code
RUNTIME=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
TMP=$(mktemp -d)
PIDS=""
cleanup() { [ -z "$PIDS" ] || kill $PIDS 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
mkdir -p "$SHARED"

ARGS=(--die-with-parent --ro-bind / / --dev-bind /dev /dev --proc /proc --tmpfs /tmp)
writable() { local p; for p in "$@"; do [ ! -e "$p" ] || { p=$(readlink -f "$p"); ARGS+=(--bind "$p" "$p"); }; done; }
readonly_() { local p; for p in "$@"; do [ ! -e "$p" ] || { p=$(readlink -f "$p"); ARGS+=(--ro-bind "$p" "$p"); }; done; }
hidden() { local p; for p in "$@"; do [ ! -d "$p" ] || ARGS+=(--tmpfs "$(readlink -f "$p")"); done; }

writable "$HOME_REAL/.claude" "$HOME_REAL/.claude.json" "$HOME_REAL/.gemini" "$HOME_REAL/.cache" "$HOME_REAL/.npm"
# the CLIs' own settings and plugins, before the repository: a plugin may be linked to this very repository
readonly_ "$HOME_REAL/.claude/settings.json" "$HOME_REAL/.claude/CLAUDE.md" "$HOME_REAL/.claude/plugins" \
  "$HOME_REAL/.claude/skills" "$HOME_REAL/.claude/agents" "$HOME_REAL/.gemini/config" \
  "$HOME_REAL/.gemini/antigravity-cli/settings.json"
writable "$SHARED" "$GIT_COMMON" "$ROOT"
readonly_ "$GIT_COMMON/hooks" "$GIT_COMMON/config" "$ROOT/.githooks" "$ROOT/.claude" "$ROOT/.agents" "$ROOT/.mcp.json" \
  "$ROOT/AGENTS.md" "$ROOT/CLAUDE.md" "$ROOT/GEMINI.md" \
  "$ROOT/unattended/run.py" "$ROOT/unattended/config.json" "$ROOT/unattended/start.sh" "$ROOT/unattended/PREAMBLE.md"
hidden "$HOME_REAL/.ssh" "$HOME_REAL/.config/gh" "$RUNTIME"

# agy keeps its login in the desktop keyring: let only the keyring through, not the whole session bus
if [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ] && command -v xdg-dbus-proxy >/dev/null; then
  xdg-dbus-proxy "$DBUS_SESSION_BUS_ADDRESS" "$TMP/bus" --filter --talk=org.freedesktop.secrets & PIDS=$!
  for _ in 1 2 3 4 5 6 7 8 9 10; do [ -S "$TMP/bus" ] && break; sleep 0.2; done
  ARGS+=(--ro-bind "$TMP/bus" "$RUNTIME/bus" --setenv DBUS_SESSION_BUS_ADDRESS "unix:path=$RUNTIME/bus")
else
  echo "start.sh: no xdg-dbus-proxy or session bus; agy may show as signed out" >&2
  ARGS+=(--unsetenv DBUS_SESSION_BUS_ADDRESS)
fi

# in the background, so that a signal to this script stops the sandbox at once
bwrap "${ARGS[@]}" --unsetenv SSH_AUTH_SOCK --unsetenv GH_TOKEN --unsetenv GITHUB_TOKEN \
  --setenv UNATTENDED_SANDBOX 1 --chdir "$ROOT" python3 -u unattended/run.py "${@:-loop}" & SANDBOX=$!
PIDS="$SANDBOX $PIDS"
wait "$SANDBOX"
