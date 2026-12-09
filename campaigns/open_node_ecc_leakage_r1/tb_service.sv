`timescale 1ns/1ps
module tb_service;
  logic clk_i = 0, rst_ni = 0, valid_i = 0;
  logic [63:0] enc_data_i = '0;
  logic [71:0] dec_codeword_i = '0;
  wire enc_valid_o, dec_valid_o, dec_detected_o, dec_corrected_o, dec_uncorrectable_o;
  wire [63:0] dec_data_o;
  wire [71:0] enc_codeword_o, dec_codeword_echo_o;
  `DUT dut (.*);
  always #5 clk_i = ~clk_i;

  logic [63:0] payload, previous_payload;
  logic [71:0] encoded, previous_encoded, received, previous_received;
  integer weight, previous_weight, count = 0;
  logic previous_valid = 0;
  integer vectors, fields, held;
  string vcd_path, vector_path;

  task automatic check_result;
    logic [2:0] expected_flags;
    begin
      if ({enc_valid_o, dec_valid_o} !== {2{previous_valid}})
        $fatal(1, "Latency or valid mismatch at transaction %0d", count);
      if (previous_valid) begin
        if (enc_codeword_o !== previous_encoded || dec_codeword_echo_o !== previous_received)
          $fatal(1, "Codeword or echo mismatch at transaction %0d", count);
        case (previous_weight)
          0: expected_flags = 3'b000;
          1: expected_flags = 3'b110;
          2: expected_flags = 3'b101;
          default: $display("UNSUPPORTED weight=%0d word=%h data=%h flags=%b",
                            previous_weight, previous_received, dec_data_o,
                            {dec_detected_o, dec_corrected_o, dec_uncorrectable_o});
        endcase
        if (previous_weight <= 2 &&
            {dec_detected_o, dec_corrected_o, dec_uncorrectable_o} !== expected_flags)
          $fatal(1, "Incorrect fault classification at transaction %0d", count);
        if (previous_weight <= 1 && dec_data_o !== previous_payload)
          $fatal(1, "Incorrect recovered payload at transaction %0d", count);
      end
    end
  endtask

  initial begin
    repeat (2) @(posedge clk_i);
    #1;
    if ({enc_valid_o, dec_valid_o, enc_codeword_o, dec_codeword_echo_o, dec_data_o,
         dec_detected_o, dec_corrected_o, dec_uncorrectable_o} !== '0)
      $fatal(1, "Synchronous reset failed");
    if (!$value$plusargs("vectors=%s", vector_path)) $fatal(1, "Provide the service vector path");
    vectors = $fopen(vector_path, "r");
    if (!vectors) $fatal(1, "Cannot open service vectors");
    fields = $fscanf(vectors, "%h %h %h %d\n", payload, encoded, received, weight);
    while (fields == 4) begin
      @(negedge clk_i);
      rst_ni = 1;
      valid_i = 1;
      enc_data_i = payload;
      dec_codeword_i = received;
      @(posedge clk_i);
      #1;
      check_result();
      previous_payload = payload;
      previous_encoded = encoded;
      previous_received = received;
      previous_weight = weight;
      previous_valid = 1;
      count = count + 1;
      fields = $fscanf(vectors, "%h %h %h %d\n", payload, encoded, received, weight);
    end
    if (!$feof(vectors) || count != 5260) $fatal(1, "Wrong vector population");
    $fclose(vectors);
    @(negedge clk_i);
    valid_i = 0;
    @(posedge clk_i);
    #1;
    check_result();
    previous_valid = 0;
    @(posedge clk_i);
    #1;
    check_result();
    $display("NODE_SERVICE_PASS vectors=%0d", count);
    if ($value$plusargs("vcd=%s", vcd_path)) begin
      if (!$value$plusargs("held=%d", held) || (held != 0 && held != 1))
        $fatal(1, "Use held=0 or held=1 with a VCD");
      @(negedge clk_i);
      enc_data_i = held ? previous_payload : 64'b0;
      dec_codeword_i = held ? previous_encoded : 72'b0;
      repeat (16) @(negedge clk_i);
      $dumpfile(vcd_path);
      $dumpvars(0, dut);
      repeat (256) @(negedge clk_i);
      #0;
      $display("NODE_HELD_WINDOW_COMPLETE state=%0d cycles=256", held);
    end
    $finish;
  end
endmodule
