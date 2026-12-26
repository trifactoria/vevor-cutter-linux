#!/usr/bin/env bash
# Install the vevor-pnc command into ~/.local/bin (a symlink to this repo's
# launcher, so `git pull` updates it).  No sudo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="${HOME}/.local/bin"
RULE="/etc/udev/rules.d/99-vevor-linux-cutter.rules"

mkdir -p "$BIN"
chmod +x "$ROOT/scripts/vevor-pnc"
ln -sfn "$ROOT/scripts/vevor-pnc" "$BIN/vevor-pnc"
echo "Installed $BIN/vevor-pnc -> $ROOT/scripts/vevor-pnc"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *) echo "Note: $BIN is not on your PATH. Add it, e.g. in ~/.bashrc:  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

if command -v uv >/dev/null 2>&1; then
  if [[ "${VEVOR_PNC_SKIP_PREFETCH:-}" != 1 ]]; then
    echo "Fetching pyusb into uv's cache..."
    uv run --no-project --quiet --with pyusb python -c "import usb.core" && echo "pyusb: ok"
  fi
else
  echo "Warning: uv not found. The USB cutter needs pyusb, which the launcher gets through uv."
  echo "Install uv:  curl -LsSf https://astral.sh/uv/install.sh | sh"
fi

command -v pdftoppm >/dev/null 2>&1 || echo "Note: pdftoppm not found (sudo apt install poppler-utils); previews will be drawn on white."

if [[ ! -e "$RULE" ]]; then
  echo
  echo "The udev rule is not installed, so the cutter's USB device is not writable by you."
  echo "Run this once (it uses sudo), then unplug and replug the cutter:"
  echo "    $ROOT/scripts/setup-udev.sh"
fi
