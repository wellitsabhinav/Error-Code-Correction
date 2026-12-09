#!/usr/bin/env bash
set -euo pipefail
cd /OpenROAD-flow-scripts/flow
tools=/OpenROAD-flow-scripts/tools/install
sha256sum -c /activity/library-inputs.sha256
mode=$1
shift
if [[ "$mode" == models ]]; then
    script=/tmp/greens-library-models.ys
    for library in "$@"; do
        if [[ "$library" == *.gz ]]; then
            expanded="/tmp/$(basename "$library" .gz)"
            gzip -dc "$library" > "$expanded"
            library="$expanded"
        fi
        printf 'read_liberty -ignore_miss_func -ignore_miss_dir -ignore_miss_data_latch -ignore_buses "%s"\n' "$library" >> "$script"
    done
    printf 'write_verilog -noattr /activity/cell_models.v\n' >> "$script"
    "$tools/yosys/bin/yosys" -Q -T -s "$script"
else
    export NODE_LIBRARIES="$*"
    "$tools/OpenROAD/bin/openroad" -exit /control/replay.tcl
fi
