set lef /OpenROAD-flow-scripts/flow/platforms/sky130hd/lef
read_lef $lef/sky130_fd_sc_hd.tlef
read_lef $lef/sky130_fd_sc_hd_merged.lef
read_liberty $::env(P4_LIBERTY)
read_verilog /phase4/control.v
link_design leakage_control
create_clock -name sample -period 10
set_input_transition 0.05 [all_inputs]
set_load 0.01 [all_outputs]

set a $::env(P4_A)
set b $::env(P4_B)
set_power_activity -input_ports [get_ports A] -activity 0 -duty $a
set_power_activity -input_ports [get_ports B] -activity 0 -duty $b
report_activity_annotation
report_power -instances [get_cells {u_nand u_xor u_xnor}] -digits 12
report_power -digits 12
