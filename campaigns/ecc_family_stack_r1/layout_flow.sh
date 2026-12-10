#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
export LC_ALL=C
tools=/OpenROAD-flow-scripts/tools/install
export OPENROAD_EXE="$tools/OpenROAD/bin/openroad"
export YOSYS_EXE="$tools/yosys/bin/yosys"
export PATH="$tools/OpenROAD/bin:$tools/yosys/bin:$PATH"
sha256sum -c /case/tool-inputs.sha256
"$OPENROAD_EXE" -version
"$YOSYS_EXE" -V

platform=$1
top=$2
seed=$3
export NODE_CLOCK_PERIOD=$4 NODE_IO_DELAY=$5 NODE_OUTPUT_LOAD=$6
fill=$7
cores=$8
shift 8
args=("DESIGN_CONFIG=/case/config.mk" FLOW_VARIANT=base "NUM_CORES=$cores"
      "CLOCK_PERIOD=$NODE_CLOCK_PERIOD" ABC_CLOCK_PERIOD_IN_PS=50000 "LIB_FILES=$*"
      LEC_CHECK=0 SEC_CHECK=0 SYNTH_REPEATABLE_BUILD=1
      "GPL_RANDOM_SEED=$seed" "GRT_SEED=$seed" "OR_SEED=$seed")
if [[ "$platform" == gf180 ]]; then
    args+=("LAYER_PARASITICS_FILE=/inputs/gf180_nominal_rc.tcl")
fi
base=/case/unfilled/results/$platform/$top/base
code=0
make "${args[@]}" WORK_HOME=/case/unfilled USE_FILL=0 "$base/6_final.odb" \
    "$base/6_final.v" "$base/6_final.spef" "$base/6_final.sdc" > /case/unfilled.log 2>&1 || code=$?
printf '%d\n' "$code" > /case/unfilled.exit
if [[ "$fill" == 1 && -f "$base/5_route.odb" && -f "$base/5_route.sdc" ]]; then
    next=/case/filled/results/$platform/$top/base
    mkdir -p "$next"
    cp "$base/5_route.odb" "$base/5_route.sdc" "$next/"
    code=0
    make "${args[@]}" WORK_HOME=/case/filled USE_FILL=1 do-6_1_fill do-6_report \
        > /case/filled.log 2>&1 || code=$?
    printf '%d\n' "$code" > /case/filled.exit
fi
