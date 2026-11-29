#!/usr/bin/env bash
set -euo pipefail
export P4_LIBERTY=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
printf '%s  %s\n' "$1" "$P4_LIBERTY" | sha256sum -c -
openroad=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
"$openroad" -version
python3 /phase4/liberty.py "$P4_LIBERTY" /campaign-run/cells.json
for a in 0 1; do
    for b in 0 1; do
        P4_A=$a P4_B=$b "$openroad" -exit /phase4/control.tcl > "/campaign-run/state_$a$b.log" 2>&1
    done
done
