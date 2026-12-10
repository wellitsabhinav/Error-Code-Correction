foreach liberty $::env(NODE_LIBRARIES) {
    read_liberty $liberty
}
set result $::env(NODE_RESULT)
read_db $result/6_final.odb
read_sdc $result/6_final.sdc
read_spef $result/6_final.spef
report_units
report_design_area
report_worst_slack -max -digits 9
report_worst_slack -min -digits 9
report_tns -max -digits 9
report_tns -min -digits 9
puts "NODE_SETUP_VIOLATIONS [sta::endpoint_violation_count max]"
puts "NODE_HOLD_VIOLATIONS [sta::endpoint_violation_count min]"
if {[info exists ::env(NODE_VCD)] && $::env(NODE_VCD) ne {}} {
    read_vcd -scope tb_service/dut $::env(NODE_VCD)
    report_activity_annotation -report_unannotated
}
report_power -digits 12
puts "NODE_REPLAY_COMPLETE"
