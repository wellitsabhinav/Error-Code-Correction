foreach liberty $::env(NODE_LIBRARIES) {
    read_liberty $liberty
}
set result $::env(NODE_RESULT)
read_db $result/6_final.odb
read_sdc $result/6_final.sdc
read_spef $result/6_final.spef
report_units
report_worst_slack -max -digits 9
report_worst_slack -min -digits 9
report_power -digits 12
puts "NODE_EXTRACTED_DIAGNOSTICS_COMPLETE"
