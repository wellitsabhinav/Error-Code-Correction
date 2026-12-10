foreach library $::env(FAMILY_LIBS) {
    read_liberty $library
}
read_db $::env(FAMILY_RESULT)/6_final.odb
read_sdc $::env(FAMILY_RESULT)/6_final.sdc
read_spef $::env(FAMILY_RESULT)/6_final.spef
report_units
report_design_area
report_worst_slack -max -digits 9
report_worst_slack -min -digits 9
report_tns -max -digits 9
report_tns -min -digits 9
puts "NODE_SETUP_VIOLATIONS [sta::endpoint_violation_count max]"
puts "NODE_HOLD_VIOLATIONS [sta::endpoint_violation_count min]"
read_vcd -scope tb_stream/dut $::env(GF_WORKLOAD)
report_activity_annotation -report_unannotated
report_power -digits 12

if {$::env(FAMILY_PLATFORM) eq "gf180"} {
    # The 5LM nominal cut-layer values are already in the repaired final ODB.
    set tech [ord::get_db_tech]
    foreach layer {Via1 Via2 Via3 Via4} {
        if {[[$tech findLayer $layer] getResistance] != 4.5} {
            error "Missing nominal via resistance on $layer"
        }
    }
    foreach {rail volts} {VDD 5.0 VSS 0.0} {
        set_pdnsim_net_voltage -net $rail -voltage $volts
        analyze_power_grid -net $rail -source_type BUMPS
        puts "FAMILY_RAIL_COMPLETE $rail"
    }
}
puts "NODE_REPLAY_COMPLETE"
