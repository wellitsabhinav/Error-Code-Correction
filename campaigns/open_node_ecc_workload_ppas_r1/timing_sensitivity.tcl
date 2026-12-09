foreach liberty $::env(NODE_LIBRARIES) {
    read_liberty $liberty
}
read_db /case/6_final.odb
read_sdc $::env(NODE_TIMING_SDC)
read_spef /case/6_final.spef
report_units
report_worst_slack -max -digits 9
report_worst_slack -min -digits 9
report_tns -max -digits 9
report_tns -min -digits 9
puts "NODE_SETUP_VIOLATIONS [sta::endpoint_violation_count max]"
puts "NODE_HOLD_VIOLATIONS [sta::endpoint_violation_count min]"
puts "NODE_FIXED_ROUTE_TIMING_COMPLETE"
