#!/usr/bin/env bash
# Make vevor-pnc reachable from your phone over your tailnet only.
#
#   ./scripts/install-pnc-phone.sh              install (or update) and start
#   ./scripts/install-pnc-phone.sh --dry-run    print what it would do, change nothing
#   ./scripts/install-pnc-phone.sh --uninstall  stop it and remove the unit and the share
#
# What it does (no sudo):
#   1. installs the vevor-pnc command (scripts/install-pnc.sh) if it is missing;
#   2. writes the systemd user unit ~/.config/systemd/user/vevor-pnc.service:
#      `vevor-pnc serve --no-open --port LOCAL --allow-host <tailnet name>`,
#      listening on 127.0.0.1 only, started at login;
#   3. `tailscale serve --bg --https=HTTPS http://127.0.0.1:LOCAL`: HTTPS on
#      the tailnet, never the open internet (serve, not funnel).
# The server answers only requests that name localhost or the tailnet name,
# so nothing else on the network, and no other web site, can drive it.
#
# Options: --port LOCAL (default 3170), --https-port N (default 8460).
# It touches only its own unit and its own tailscale serve port: it refuses
# if that port is already shared to something else.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOCAL_PORT=3170
HTTPS_PORT=8460
DRY=0
UNINSTALL=0
UNIT_NAME=vevor-pnc.service
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT="$UNIT_DIR/$UNIT_NAME"
BIN="$HOME/.local/bin/vevor-pnc"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --port) LOCAL_PORT="$2"; shift ;;
    --https-port) HTTPS_PORT="$2"; shift ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

run() {
  if [[ $DRY == 1 ]]; then echo "would run: $*"; else "$@"; fi
}

command -v tailscale >/dev/null 2>&1 || { echo "tailscale is not installed or not on PATH" >&2; exit 1; }

if [[ $UNINSTALL == 1 ]]; then
  run systemctl --user disable --now "$UNIT_NAME" || true
  run tailscale serve --https="$HTTPS_PORT" off || true
  if [[ $DRY == 1 ]]; then echo "would remove: $UNIT"; else rm -f "$UNIT"; fi
  run systemctl --user daemon-reload
  echo "vevor-pnc phone access removed."
  exit 0
fi

# the tailnet name of this machine, e.g. laptop.tailnet-name.ts.net
TS_NAME="$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
if [[ -z "$TS_NAME" ]]; then
  echo "could not read this machine's tailnet name (is tailscale up?)" >&2
  exit 1
fi

# the https port must be free or already ours
SERVE_JSON="$(tailscale serve status --json 2>/dev/null || echo '{}')"
CURRENT="$(printf '%s' "$SERVE_JSON" | python3 -c '
import json, sys
port = sys.argv[1]
try:
    d = json.load(sys.stdin) or {}
except ValueError:
    d = {}
for hp, web in (d.get("Web") or {}).items():
    if hp.rsplit(":", 1)[-1] == port:
        for h in (web.get("Handlers") or {}).values():
            print(h.get("Proxy", "?"))
' "$HTTPS_PORT")"
WANT="http://127.0.0.1:$LOCAL_PORT"
if [[ -n "$CURRENT" && "$CURRENT" != "$WANT" ]]; then
  echo "tailscale serve port $HTTPS_PORT already goes to $CURRENT: pick another with --https-port" >&2
  exit 1
fi

# the local port must be free or already ours
if [[ $DRY == 0 ]] && command -v ss >/dev/null 2>&1; then
  if ss -ltn "sport = :$LOCAL_PORT" | grep -q LISTEN \
     && ! systemctl --user is-active --quiet "$UNIT_NAME"; then
    echo "127.0.0.1:$LOCAL_PORT is already in use by another program: pick another with --port" >&2
    exit 1
  fi
fi

if [[ ! -x "$BIN" ]]; then
  run "$ROOT/scripts/install-pnc.sh"
fi

UNIT_TEXT="[Unit]
Description=vevor-pnc: print-and-cut page for the phone (127.0.0.1:$LOCAL_PORT, tailnet https :$HTTPS_PORT)

[Service]
ExecStart=%h/.local/bin/vevor-pnc serve --no-open --port $LOCAL_PORT --allow-host $TS_NAME
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"

if [[ $DRY == 1 ]]; then
  echo "would write $UNIT:"
  printf '%s' "$UNIT_TEXT" | sed 's/^/    /'
else
  mkdir -p "$UNIT_DIR"
  printf '%s' "$UNIT_TEXT" > "$UNIT"
  echo "wrote $UNIT"
fi

run systemctl --user daemon-reload
run systemctl --user enable "$UNIT_NAME"
# restart only our own unit, so an update takes effect
run systemctl --user restart "$UNIT_NAME"
if [[ "$CURRENT" != "$WANT" ]]; then
  run tailscale serve --bg --https="$HTTPS_PORT" "$WANT"
fi

echo
echo "vevor-pnc on the phone (Tailscale on): https://$TS_NAME:$HTTPS_PORT"
echo "On this laptop:                       http://127.0.0.1:$LOCAL_PORT"
echo "Logs: journalctl --user -u $UNIT_NAME -f"
