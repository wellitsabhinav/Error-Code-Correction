#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
export LC_ALL=C
tools=/OpenROAD-flow-scripts/tools/install
sha256sum -c /layout/tool-inputs.sha256
mode=$1
shift
if [[ "$mode" == models ]]; then
    script=/tmp/family-models.ys
    for library in "$@"; do
        if [[ "$library" == *.gz ]]; then
            expanded="/tmp/$(basename "$library" .gz)"
            gzip -dc "$library" > "$expanded"
            library="$expanded"
        fi
        printf 'read_liberty -ignore_miss_func -ignore_miss_dir -ignore_miss_data_latch -ignore_buses "%s"\n' "$library" >> "$script"
    done
    printf 'write_verilog -noattr /work/cell_models.v\n' >> "$script"
    "$tools/yosys/bin/yosys" -Q -T -s "$script"
else
    failed=0
    for op in "$@"; do
        code=0
        GF_WORKLOAD="/work/$op/activity.vcd" "$tools/OpenROAD/bin/openroad" -no_init -exit /control/activity.tcl \
            > "/work/$op/openroad.log" 2>&1 || code=$?
        printf '%s\n' "$code" > "/work/$op/openroad.exit"
        if [[ "$code" != 0 ]]; then failed=1; fi
    done
    exit "$failed"
fi
