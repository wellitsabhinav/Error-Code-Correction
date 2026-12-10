#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
tools=/OpenROAD-flow-scripts/tools/install
export OPENROAD_EXE="$tools/OpenROAD/bin/openroad"
export YOSYS_EXE="$tools/yosys/bin/yosys"
export PATH="$tools/OpenROAD/bin:$tools/yosys/bin:$PATH"
"$OPENROAD_EXE" -version
"$YOSYS_EXE" -V
sha256sum -c /run/library-inputs.sha256

platform=$1
top=$2
seed=$3
export NODE_CLOCK_PERIOD=$4 NODE_IO_DELAY=$5 NODE_OUTPUT_LOAD=$6
shift 6
result="/run/results/$platform/$top/base"
params=("DESIGN_CONFIG=/run/config.mk" WORK_HOME=/run FLOW_VARIANT=base
  "CLOCK_PERIOD=$NODE_CLOCK_PERIOD" ABC_CLOCK_PERIOD_IN_PS=10000
  "LIB_FILES=$*" "TEMPERATURE=${NODE_TEMPERATURE_C}C" "VOLTAGE=$NODE_VOLTAGE"
  NUM_CORES=1 LEC_CHECK=0 SYNTH_REPEATABLE_BUILD=1
  "GPL_RANDOM_SEED=$seed" "GRT_SEED=$seed" "OR_SEED=$seed")
make "${params[@]}" "$result/6_final.odb" "$result/6_final.v" \
  "$result/6_final.spef" "$result/6_final.sdc"

# Reopen the extracted implementation with the same library and SDC.
export NODE_RESULT="$result" NODE_LIBRARIES="$*"
"$OPENROAD_EXE" -exit /inputs/diagnostics.tcl > /run/diagnostics.log 2>&1
if [[ -n "${NODE_SENSITIVITY_LIBRARIES:-}" ]]; then
    export NODE_LIBRARIES="$NODE_SENSITIVITY_LIBRARIES"
    "$OPENROAD_EXE" -exit /inputs/diagnostics.tcl > /run/diagnostics_ss_fixed_rc.log 2>&1
fi
