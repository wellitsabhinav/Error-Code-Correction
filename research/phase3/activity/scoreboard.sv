`timescale 1ps/1ps

module p3_gate_tb;
  localparam K = `P3_DATA_WIDTH;
  localparam N = `P3_WORD_WIDTH;
  localparam COUNT = `P3_CYCLES;
  localparam PERIOD = `P3_PERIOD_PS;
  localparam LATENCY = `P3_LATENCY;
  localparam VEC_WIDTH = 2*K + 2*N + 5;
  localparam EXCLUSIVE = `P3_EXCLUSIVE;
  reg clk_i = 0, rst_ni = 0, valid_i = 0, write_i = 0;
  reg [K-1:0] enc_data_i = 0;
  reg [N-1:0] dec_codeword_i = 0;
  wire enc_valid_o, dec_valid_o, dec_detected_o, dec_corrected_o, dec_uncorrectable_o;
  wire [N-1:0] enc_codeword_o, dec_codeword_echo_o;
  wire [K-1:0] dec_data_o;
  reg [VEC_WIDTH-1:0] vectors [0:COUNT-1];
  reg [N+K+2:0] unused;
  reg expect_valid, expect_write, expect_enc, expect_dec;
  reg [N-1:0] expected_enc_word;
  reg [K-1:0] expected_dec_data;
  reg [2:0] expected_flags;
  integer cycle = 0, writes = 0, reads = 0, index, completed_index, echo_index;

  `P3_TOP dut(.*);
  always #(PERIOD/2) clk_i = ~clk_i;

  initial begin
    $readmemh("vectors.hex", vectors);
    $dumpfile("gate.vcd");
    $dumpvars(0, dut);
    repeat (6) @(negedge clk_i);
    rst_ni = 1;
    for (index = 0; index < COUNT; index = index + 1) begin
      {valid_i, write_i, enc_data_i, dec_codeword_i, unused} = vectors[index];
      @(negedge clk_i);
    end
    {valid_i, write_i, enc_data_i, dec_codeword_i} = '0;
    repeat (4) @(negedge clk_i);
    #1;
    if (writes != `P3_WRITES || reads != `P3_READS)
      $fatal(1, "Wrong count, writes=%0d reads=%0d", writes, reads);
    $display("SCOREBOARD_PASS writes=%0d reads=%0d", writes, reads);
    $finish;
  end

  always @(posedge clk_i) begin
    #1;
    if (!rst_ni) begin
      if ({enc_valid_o, dec_valid_o, enc_codeword_o, dec_data_o, dec_codeword_echo_o,
           dec_detected_o, dec_corrected_o, dec_uncorrectable_o} !== '0)
        $fatal(1, "Reset mismatch");
    end else begin
      completed_index = cycle - LATENCY;
      echo_index = cycle - 1;
      expect_enc = 0;
      expect_dec = 0;
      if (completed_index >= 0 && completed_index < COUNT) begin
        expect_valid = vectors[completed_index][VEC_WIDTH-1];
        expect_write = vectors[completed_index][VEC_WIDTH-2];
        {expected_enc_word, expected_dec_data, expected_flags} = vectors[completed_index][N+K+2:0];
        expect_enc = expect_valid && (!EXCLUSIVE || expect_write);
        expect_dec = expect_valid && (!EXCLUSIVE || !expect_write);
      end
      if (enc_valid_o !== expect_enc || dec_valid_o !== expect_dec)
        $fatal(1, "Valid mismatch at cycle %0d", cycle);
      if (expect_enc) begin
        if (enc_codeword_o !== expected_enc_word)
          $fatal(1, "Encode mismatch at cycle %0d", cycle);
        writes = writes + 1;
      end
      if (expect_dec) begin
        if (dec_data_o !== expected_dec_data ||
            {dec_detected_o, dec_corrected_o, dec_uncorrectable_o} !== expected_flags)
          $fatal(1, "Decode mismatch at cycle %0d", cycle);
        reads = reads + 1;
      end
      if (echo_index >= 0 && echo_index < COUNT && vectors[echo_index][VEC_WIDTH-1] &&
          (!EXCLUSIVE || !vectors[echo_index][VEC_WIDTH-2]) &&
          dec_codeword_echo_o !== vectors[echo_index][N+K+3 +: N])
        $fatal(1, "Raw received word echo mismatch at cycle %0d", cycle);
      cycle = cycle + 1;
    end
  end
endmodule
