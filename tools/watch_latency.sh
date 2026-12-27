#!/bin/bash
# Round J: tests/realapp_watch_driver.py in library mode, against a COPY of Pryme's library
# database, settings and thumbnails in a scratch HOME/XDG, with LOC a scratch folder of copied
# book folders (on /mnt/DriveD for the FUSE drive). Only books under LOC are edited; deletes
# outside the scratch folders are refused.
# Usage: tools/watch_latency.sh SCRATCH LOC OUT.json
set -euo pipefail
S="$(realpath -m "$1")"; LOC="$(realpath "$2")"; OUT="$(realpath -m "$3")"
REAL_DATA="$HOME/.local/share/fabulor"; REAL_CONF="$HOME/.config/Fabulor/Fabulor.conf"
mkdir -p "$S/home" "$S/config/Fabulor" "$S/data/fabulor" "$S/cache/fabulor" "$S/state"
[ -f "$S/data/fabulor/library.db" ] || sqlite3 "$REAL_DATA/library.db" ".backup '$S/data/fabulor/library.db'"
[ -f "$S/config/Fabulor/Fabulor.conf" ] || cp "$REAL_CONF" "$S/config/Fabulor/Fabulor.conf"
[ -d "$S/cache/fabulor/thumbnails_v2" ] || cp -r --reflink=auto "$HOME/.cache/fabulor/thumbnails_v2" "$S/cache/fabulor/"
cd "$(dirname "$0")/../tests"
source ../fabulorenv/bin/activate
HOME="$S/home" XDG_CONFIG_HOME="$S/config" XDG_DATA_HOME="$S/data" XDG_CACHE_HOME="$S/cache" \
XDG_STATE_HOME="$S/state" PROBE_SCRATCH="$S" QT_QPA_PLATFORM=offscreen \
python realapp_watch_driver.py library "$LOC" | grep '^RESULT ' | sed 's/^RESULT //' > "$OUT"
cat "$OUT"
