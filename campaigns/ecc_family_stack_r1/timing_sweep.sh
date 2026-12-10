#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
export LC_ALL=C
sha256sum -c /work/libraries.sha256
openroad=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
for period in "$@"; do
    code=0
    FAMILY_SDC="/work/clock_${period}.sdc" "$openroad" -no_init -exit /work/timing_sweep.tcl \
        > "/work/clock_${period}.log" 2>&1 || code=$?
    printf '%d\n' "$code" > "/work/clock_${period}.exit"
done
