read_liberty $::env(P4_LIBERTY)
read_db $::env(P4_NETLIST)/6_final.odb
read_sdc $::env(P4_NETLIST)/6_final.sdc
read_spef $::env(P4_NETLIST)/6_final.spef
read_vcd -scope p3_gate_tb/dut /tmp/window.vcd
report_activity_annotation
report_power -digits 12
report_power -instances [get_cells *] -digits 12 > /campaign-run/$::env(P4_WORKLOAD).rpt
report_activity_annotation
