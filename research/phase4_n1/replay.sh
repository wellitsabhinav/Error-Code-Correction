#!/usr/bin/env bash
set -euo pipefail
export P4_LIBERTY=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
job=$1
printf '%s  %s\n' "$2" "$P4_LIBERTY" | sha256sum -c -
export P4_NETLIST=/phase3/eda/$job/results/sky130hd/p3_codec/seed17
shift 2
openroad=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
for workload in "$@"; do
    gzip -dc "/phase3/activity/$job/$workload/window.vcd.gz" > /tmp/window.vcd
    export P4_WORKLOAD=$workload
    "$openroad" -exit /phase4/replay.tcl > "/campaign-run/$workload.log" 2>&1
done
