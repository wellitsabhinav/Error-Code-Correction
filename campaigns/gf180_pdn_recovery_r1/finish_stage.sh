#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
export LC_ALL=C
tools=/OpenROAD-flow-scripts/tools/install
export OPENROAD_EXE="$tools/OpenROAD/bin/openroad"
export YOSYS_EXE="$tools/yosys/bin/yosys"
export PATH="$tools/OpenROAD/bin:$tools/yosys/bin:$PATH"
"$OPENROAD_EXE" -version
sha256sum -c /case/tool-inputs.sha256
mode=$1
work="/case/$mode"
rc="$PWD/platforms/gf180/setRC.tcl"
if [[ "$mode" == repaired ]]; then
    rc=/control/gf180_nominal_rc.tcl
    cp platforms/gf180/lef/gf180mcu_5LM_1TM_9K_9t_tech.lef /case/stack.tech.lef
    cp platforms/gf180/setRC.tcl /case/stock_setRC.tcl
fi
make "DESIGN_CONFIG=$work/config.mk" "WORK_HOME=$work" FLOW_VARIANT=base \
    "LAYER_PARASITICS_FILE=$rc" LEC_CHECK=0 SEC_CHECK=0 NUM_CORES=1 do-6_report
printf 'GF180_FINISH_COMPLETE %s\n' "$mode"
