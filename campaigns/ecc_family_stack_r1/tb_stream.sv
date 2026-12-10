`timescale 1ns/1ps
module tb_stream;
  localparam integer N = `WORD_BITS;
  localparam integer PERIOD_NS = 50;
  logic clk_i = 0, rst_ni = 0, valid_i = 0;
  logic [63:0] enc_data_i = 0;
  logic [N-1:0] dec_codeword_i = 0;
  wire enc_valid_o, dec_valid_o, dec_detected_o, dec_corrected_o, dec_uncorrectable_o;
  wire [63:0] dec_data_o;
  wire [N-1:0] enc_codeword_o, dec_codeword_echo_o;
  `DUT dut (.*);
  always #(PERIOD_NS / 2) clk_i = ~clk_i;

  string vectors_path, vcd_path;
  integer f, n, warmup, index, active, admitted = 0, completed = 0;
  integer checked = 0, diagnostics = 0;
  logic recording, previous_valid = 0, has_previous = 0;
  logic [63:0] data, expected_data, prev_data;
  logic [N-1:0] expected_enc, received, prev_enc, prev_received;
  logic [2:0] flags, prev_flags;
  integer check_this, previous_check;
  time started;

  task automatic check_previous(input integer observed_index);
    reg [2:0] actual_flags;
    begin
      if ({enc_valid_o, dec_valid_o} !== {2{previous_valid}})
        $fatal(1, "Valid latency mismatch at %0d", observed_index);
      if (has_previous) begin
        actual_flags = {dec_detected_o, dec_corrected_o, dec_uncorrectable_o};
        if (enc_codeword_o !== prev_enc || dec_codeword_echo_o !== prev_received)
          $fatal(1, "Stored word or echo mismatch at %0d", observed_index);
        if (previous_check != 0) begin
          if (actual_flags !== prev_flags || (prev_flags != 5 && dec_data_o !== prev_data))
            $fatal(1, "ECC service mismatch at %0d with flags %b and payload %h", observed_index, actual_flags, dec_data_o);
          checked = checked + 1;
        end else if (observed_index >= 0) begin
          if ((^actual_flags === 1'bx) || (^dec_data_o === 1'bx))
            $fatal(1, "Indeterminate response for diagnostic input %0d", observed_index);
          $display("GREENS_DIAGNOSTIC flags=%0d payload_equal=%0d", actual_flags, dec_data_o == prev_data);
          diagnostics = diagnostics + 1;
        end
      end
    end
  endtask

  initial begin
    if (!$value$plusargs("vectors=%s", vectors_path) || !$value$plusargs("count=%d", n) ||
        !$value$plusargs("active=%d", active) || !$value$plusargs("warmup=%d", warmup) ||
        n <= 0 || warmup < 0 || (active != 0 && active != 1))
      $fatal(1, "Require vector input, measured count, active and warmup");
    recording = $value$plusargs("vcd=%s", vcd_path);
    if (recording && warmup == 0) $fatal(1, "A cyclic activity window requires warmup");
    f = $fopen(vectors_path, "r");
    if (!f) $fatal(1, "Cannot open vectors");
    repeat (2) @(posedge clk_i);
    #1;
    if ({enc_valid_o, dec_valid_o, enc_codeword_o, dec_data_o, dec_codeword_echo_o,
         dec_detected_o, dec_corrected_o, dec_uncorrectable_o} !== '0)
      $fatal(1, "Reset outputs are nonzero");

    for (index = -warmup; index < n; index = index + 1) begin
      if ($fscanf(f, "%h %h %h %h %h %d\n", data, expected_enc, received, expected_data, flags, check_this) != 6)
        $fatal(1, "Incomplete vector at %0d", index);
      @(negedge clk_i);
      if (recording && index == 0) begin
        started = $time;
        $dumpfile(vcd_path);
        $dumpvars(0, dut);
      end
      #1;
      rst_ni = 1;
      valid_i = active[0];
      enc_data_i = data;
      dec_codeword_i = received;
      @(posedge clk_i);
      #1;
      check_previous(index - 1);
      if (index >= 0) begin
        admitted = admitted + (valid_i ? 1 : 0);
        completed = completed + (dec_valid_o ? 1 : 0);
      end
      previous_valid = active[0];
      has_previous = 1;
      prev_enc = expected_enc;
      prev_received = received;
      prev_data = expected_data;
      prev_flags = flags;
      previous_check = check_this;
    end
    if (!$feof(f)) $fatal(1, "Extra vectors");
    $fclose(f);

    @(negedge clk_i);
    if (recording) begin
      #0;
      if ($time - started != PERIOD_NS * n || admitted != n * active || completed != admitted)
        $fatal(1, "Incorrect activity denominator or window duration");
      $display("GREENS_ACTIVITY_PASS admitted=%0d completed=%0d window_ns=%0d", admitted, completed, $time-started);
    end else begin
      valid_i = 0;
      @(posedge clk_i);
      #1;
      check_previous(n - 1);
      completed = completed + (dec_valid_o ? 1 : 0);
      if (completed != admitted) $fatal(1, "Missing final protection response");
      $display("GREENS_INJECTION_PASS checked=%0d diagnostics=%0d", checked, diagnostics);
    end
    $finish;
  end
endmodule
