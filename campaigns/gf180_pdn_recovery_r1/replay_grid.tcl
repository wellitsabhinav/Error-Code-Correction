read_liberty $::env(PLATFORM_DIR)/lib/gf180mcu_fd_sc_mcu9t5v0__tt_025C_5v00.lib.gz
set result $::env(GF180_RESULT)
set window $::env(GF180_WINDOW)
read_db $result/6_final.odb
read_sdc $result/6_final.sdc
read_spef $result/6_final.spef
source /control/gf180_nominal_rc.tcl

report_units
report_design_area
report_worst_slack -max -digits 9
report_worst_slack -min -digits 9
report_tns -max -digits 9
report_tns -min -digits 9
puts "NODE_SETUP_VIOLATIONS [sta::endpoint_violation_count max]"
puts "NODE_HOLD_VIOLATIONS [sta::endpoint_violation_count min]"
read_vcd -scope tb_workload/dut $window/activity.vcd
report_activity_annotation -report_unannotated
report_power -digits 12

foreach {rail volts} {VDD 5.0 VSS 0.0} {
    set_pdnsim_net_voltage -net $rail -voltage $volts
    check_power_grid -net $rail
    analyze_power_grid -net $rail -source_type BUMPS \
        -voltage_file $window/$rail-voltage.csv -error_file $window/$rail-errors.rpt
    puts "GF180_RAIL_COMPLETE $rail"
}
puts "NODE_REPLAY_COMPLETE"
