#!/bin/bash
# Runs tools/merge_trial.py against COPIES of a library database and settings file, with
# HOME/XDG pointing into a scratch folder. The first call for a scratch folder copies the
# database (sqlite3 .backup), the settings file and the thumbnail cache; later calls reuse
# them, so a second tree (main) can open what the first one left.
# Usage: tools/merge_trial.sh SCRATCH DB_SOURCE CONF_SOURCE SRC_DIR LABEL OUT.json [--full-scan]
set -euo pipefail
S="$(realpath -m "$1")"; DB="$2"; CONF="$3"; SRC="$(realpath "$4")"; LABEL="$5"; OUT="$(realpath -m "$6")"
shift 6
mkdir -p "$S/home" "$S/config/Fabulor" "$S/data/fabulor" "$S/cache/fabulor" "$S/state"
[ -f "$S/data/fabulor/library.db" ] || sqlite3 "$DB" ".backup '$S/data/fabulor/library.db'"
[ -f "$S/config/Fabulor/Fabulor.conf" ] || cp "$CONF" "$S/config/Fabulor/Fabulor.conf"
[ -d "$S/cache/fabulor/thumbnails_v2" ] || cp -r --reflink=auto "$HOME/.cache/fabulor/thumbnails_v2" "$S/cache/fabulor/"
cd "$(dirname "$0")/.."
source fabulorenv/bin/activate
HOME="$S/home" XDG_CONFIG_HOME="$S/config" XDG_DATA_HOME="$S/data" XDG_CACHE_HOME="$S/cache" \
XDG_STATE_HOME="$S/state" PROBE_SCRATCH="$S" QT_QPA_PLATFORM=offscreen \
python tools/merge_trial.py run "$SRC" "$LABEL" "$OUT" "$@"
