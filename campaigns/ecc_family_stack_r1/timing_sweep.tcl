foreach library $::env(FAMILY_LIBS) {
    read_liberty $library
}
read_db $::env(FAMILY_RESULT)/6_final.odb
read_sdc $::env(FAMILY_SDC)
read_spef $::env(FAMILY_RESULT)/6_final.spef
report_units
report_worst_slack -max -digits 9
report_worst_slack -min -digits 9
report_tns -max -digits 9
report_tns -min -digits 9
puts "NODE_SETUP_VIOLATIONS [sta::endpoint_violation_count max]"
puts "NODE_HOLD_VIOLATIONS [sta::endpoint_violation_count min]"
puts "FAMILY_TIMING_COMPLETE"
