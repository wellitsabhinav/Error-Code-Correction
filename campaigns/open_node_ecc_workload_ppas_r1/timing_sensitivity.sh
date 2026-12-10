#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
export LC_ALL=C
corner=$1
shift
output=/case/$corner
sha256sum -c "$output/libraries.sha256"
export NODE_LIBRARIES
NODE_LIBRARIES=$(awk '{print $2}' "$output/libraries.sha256" | paste -sd' ' -)
openroad=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
"$openroad" -version
fail=0
for clock in "$@"; do
    code=0
    NODE_TIMING_SDC="/case/$clock.sdc" "$openroad" -exit /control/timing_sensitivity.tcl \
        > "$output/$clock.log" 2>&1 || code=$?
    printf '%s\n' "$code" > "$output/$clock.exit"
    if [[ "$code" != 0 ]]; then fail=1; fi
done
exit "$fail"
