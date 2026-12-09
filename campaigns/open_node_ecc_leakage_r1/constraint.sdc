set clk_period $::env(NODE_CLOCK_PERIOD)
set io_delay $::env(NODE_IO_DELAY)
set output_load $::env(NODE_OUTPUT_LOAD)
create_clock -name clk_i -period $clk_period [get_ports clk_i]
set non_clock_inputs [lsearch -inline -all -not -exact [all_inputs] [get_ports clk_i]]
set_input_delay $io_delay -clock clk_i $non_clock_inputs
set_output_delay $io_delay -clock clk_i [all_outputs]
set_load $output_load [all_outputs]
