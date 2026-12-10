`timescale 1ns/1ps
module tb_workload;
  localparam integer CYCLES = 256, WARMUP = 16;
  logic clk_i = 0, rst_ni = 0, valid_i = 0;
  logic [63:0] enc_data_i = '0;
  logic [71:0] dec_codeword_i = '0;
  wire enc_valid_o, dec_valid_o, dec_detected_o, dec_corrected_o, dec_uncorrectable_o;
  wire [63:0] dec_data_o;
  wire [71:0] enc_codeword_o, dec_codeword_echo_o;
  `DUT dut (.*);
  always #5 clk_i = ~clk_i;

  logic [63:0] encoder_payload [CYCLES];
  logic [71:0] encoder_expected [CYCLES], decoder_word [CYCLES];
  logic [63:0] decoder_expected [CYCLES];
  integer weight [CYCLES];
  integer input_file, slot, entry, previous, count_in = 0, count_out = 0, active;
  time started;
  logic prev_valid = 0;
  logic [2:0] flags;
  string vector_path, waveform_path;

  initial begin
    if (!$value$plusargs("vectors=%s", vector_path) || !$value$plusargs("waveform=%s", waveform_path) ||
        !$value$plusargs("active=%d", active) || (active != 0 && active != 1))
      $fatal(1, "Provide vectors, waveform and active arguments");
    input_file = $fopen(vector_path, "r");
    if (!input_file) $fatal(1, "Cannot open workload vectors");
    for (entry = 0; entry < CYCLES; entry = entry + 1) begin
      if ($fscanf(input_file, "%h %h %h %h %d\n", encoder_payload[entry], encoder_expected[entry],
                  decoder_word[entry], decoder_expected[entry], weight[entry]) != 5)
        $fatal(1, "Incomplete input vector %0d", entry);
    end
    if (!$feof(input_file)) $fatal(1, "Input has extra vectors");
    $fclose(input_file);
    repeat (2) @(posedge clk_i);
    #1;
    if ({enc_valid_o, dec_valid_o, enc_codeword_o, dec_codeword_echo_o, dec_data_o,
         dec_detected_o, dec_corrected_o, dec_uncorrectable_o} !== '0)
      $fatal(1, "Reset failed");

    for (slot = -WARMUP; slot < CYCLES; slot = slot + 1) begin
      entry = (slot + CYCLES) % CYCLES;
      @(negedge clk_i);
      if (slot == 0) begin
        started = $time;
        $dumpfile(waveform_path);
        $dumpvars(0, dut);
      end
      #1;
      rst_ni = 1;
      valid_i = active[0];
      enc_data_i = encoder_payload[entry];
      dec_codeword_i = decoder_word[entry];
      @(posedge clk_i);
      #1;
      if ({enc_valid_o, dec_valid_o} !== {2{prev_valid}})
        $fatal(1, "Valid or latency mismatch at slot %0d", slot);
      if (slot > -WARMUP) begin
        case (weight[previous])
          0: flags = 3'b000;
          1: flags = 3'b110;
          2: flags = 3'b101;
          default: $fatal(1, "Unexpected workload fault class");
        endcase
        if (enc_codeword_o !== encoder_expected[previous] ||
            dec_codeword_echo_o !== decoder_word[previous] ||
            {dec_detected_o, dec_corrected_o, dec_uncorrectable_o} !== flags ||
            (weight[previous] < 2 && dec_data_o !== decoder_expected[previous]))
          $fatal(1, "Service failure at slot %0d", slot);
      end
      if (slot >= 0) begin
        count_in = count_in + (valid_i ? 1 : 0);
        count_out = count_out + (dec_valid_o ? 1 : 0);
      end
      previous = entry;
      prev_valid = active[0];
    end
    @(negedge clk_i);
    #0;
    if (count_in != CYCLES * active || count_out != count_in || $time - started != 10 * CYCLES)
      $fatal(1, "Measured operation count or clock window failed");
    $display("GREENS_WINDOW_PASS admitted=%0d completed=%0d window_ns=%0d", count_in, count_out, $time-started);
    $finish;
  end
endmodule
