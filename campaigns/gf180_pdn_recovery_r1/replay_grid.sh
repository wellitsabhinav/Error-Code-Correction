#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
export LC_ALL=C
export PLATFORM=gf180 METAL_OPTION=5LM_1TM KVALUE=9 TRACK_OPTION=9t CORNER=TC
export PLATFORM_DIR="$PWD/platforms/gf180"
export GF180_RESULT="/case/repaired/results/gf180/$1/base"
shift
sha256sum -c /case/tool-inputs.sha256
openroad=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
"$openroad" -version
fail=0
for op in "$@"; do
    export GF180_WINDOW="/case/workloads/$op"
    code=0
    "$openroad" -no_init -exit /control/replay_grid.tcl > "$GF180_WINDOW/activity.log" 2>&1 || code=$?
    printf '%s\n' "$code" > "$GF180_WINDOW/activity.exit"
    if [[ "$code" != 0 ]]; then fail=1; fi
done
exit "$fail"
