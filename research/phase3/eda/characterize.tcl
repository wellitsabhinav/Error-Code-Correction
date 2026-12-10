set result $::env(P3_RESULTS)
if {![info exists ::env(P3_SYNTH_ONLY)]} {
    # Export semantics independently of ODB serialization and run paths.
    read_db $result/3_3_place_gp.odb
    set block [ord::get_db_block]
    set rows {}
    foreach inst [$block getInsts] {
        lassign [$inst getLocation] x y
        lappend rows [list [$inst getName] [[$inst getMaster] getName] $x $y [$inst getOrient]]
    }
    set out [open /campaign-run/global-placement.txt w]
    foreach row [lsort -dictionary $rows] {
        puts $out $row
    }
    close $out
} else {
    read_liberty $::env(P3_LIBERTY)
    read_db $result/1_synth.odb
    read_sdc $result/1_synth.sdc
    report_design_area
    report_worst_slack -max -digits 9
    report_worst_slack -min -digits 9
    puts "PHASE3_SYNTH_STA_COMPLETE"
}
