#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

gcc -O2 -Wall \
  "$ROOT/vevor-cut/src/vevor-cut.c" \
  -o "$ROOT/vevor-cut/vevor-cut" \
  -lusb-1.0

mkdir -p "$HOME/.local/bin"
cp "$ROOT/vevor-cut/vevor-cut" "$HOME/.local/bin/vevor-cut"

echo "Installed: $HOME/.local/bin/vevor-cut"
