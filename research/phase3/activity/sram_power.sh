#!/usr/bin/env bash
set -euo pipefail
tools=/OpenROAD-flow-scripts/tools/install
export P3_MACRO_SCOPE="$1"
"$tools/OpenROAD/bin/openroad" -exit /phase3-activity/sram_power.tcl
