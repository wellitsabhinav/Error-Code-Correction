read_liberty /OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
foreach lib [lsort [glob /macro-views/*/*_tt_025C_1v80.lib]] {
    read_liberty $lib
}
read_db /routed/6_final.odb
read_sdc /routed/6_final.sdc
read_spef /routed/6_final.spef
read_vcd -scope $::env(P3_MACRO_SCOPE) /activity/window.vcd
report_activity_annotation > /campaign-run/annotation.rpt
report_activity_annotation -report_unannotated > /campaign-run/unannotated.rpt
report_power -digits 12 > /campaign-run/power.rpt
report_activity_annotation > /campaign-run/annotation_after_power.rpt
