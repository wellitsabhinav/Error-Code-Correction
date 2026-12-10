#!/usr/bin/env bash
set -euo pipefail

cd /OpenROAD-flow-scripts/flow
tools=/OpenROAD-flow-scripts/tools/install
export OPENROAD_EXE="$tools/OpenROAD/bin/openroad"
export YOSYS_EXE="$tools/yosys/bin/yosys"
export PATH="$tools/OpenROAD/bin:$tools/yosys/bin:$PATH"
export P3_LIBERTY="$PWD/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib"
"$OPENROAD_EXE" -version
"$YOSYS_EXE" -V
printf '%s  %s\n' "$1" "$P3_LIBERTY" "$2" "$PWD/platforms/sky130hd/config.mk" | sha256sum -c -
shift 2
mode=$1
if [[ "$mode" == preflight ]]; then
    sha256sum scripts/{global_place,global_route,detail_route,cts,floorplan,synth}.tcl
    exit
fi
config=$2
top=$3
variant=$4
export CLOCK_PERIOD=$5
seed=$6
shift 6

export P3_RESULTS="/campaign-run/results/sky130hd/$top/$variant"
set -x
parameters=("DESIGN_CONFIG=$config" WORK_HOME=/campaign-run "FLOW_VARIANT=$variant"
    "CLOCK_PERIOD=$CLOCK_PERIOD" "ABC_CLOCK_PERIOD_IN_PS=$(awk -v ns="$CLOCK_PERIOD" 'BEGIN { printf "%d", ns * 1000 }')"
    NUM_CORES=1 LEC_CHECK=0 "OPENROAD_EXE=$OPENROAD_EXE" "YOSYS_EXE=$YOSYS_EXE"
    "GPL_RANDOM_SEED=$seed" "GRT_SEED=$seed" "OR_SEED=$seed" "$@")
if [[ "$mode" == synth ]]; then
    make "${parameters[@]}" "$P3_RESULTS/1_synth.odb"
    export P3_SYNTH_ONLY=1
else
    make "${parameters[@]}" "$P3_RESULTS/6_final.odb" "$P3_RESULTS/6_final.v" \
        "$P3_RESULTS/6_final.spef" "$P3_RESULTS/6_final.sdc"
fi
"$OPENROAD_EXE" -exit /phase3/characterize.tcl
