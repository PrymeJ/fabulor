#!/bin/bash
# Runs tools/change_check_frame_probe.py with a scratch HOME/XDG holding COPIES of the real
# library database, covers and config. The real book folders are read, never written.
# Usage: tools/change_check_frame_probe.sh SCRATCH_DIR OUT.json
set -euo pipefail
S="$(realpath -m "$1")"; OUT="$(realpath -m "$2")"
REAL_DATA="$HOME/.local/share/fabulor"; REAL_CONF="$HOME/.config/Fabulor/Fabulor.conf"
mkdir -p "$S/home" "$S/config/Fabulor" "$S/data/fabulor" "$S/cache" "$S/state"
[ -f "$S/data/fabulor/library.db" ] || sqlite3 "$REAL_DATA/library.db" ".backup '$S/data/fabulor/library.db'"
cp -n "$REAL_CONF" "$S/config/Fabulor/Fabulor.conf"
cd "$(dirname "$0")/.."
source fabulorenv/bin/activate
HOME="$S/home" XDG_CONFIG_HOME="$S/config" XDG_DATA_HOME="$S/data" XDG_CACHE_HOME="$S/cache" \
XDG_STATE_HOME="$S/state" PROBE_SCRATCH="$S" python tools/change_check_frame_probe.py "$OUT"
