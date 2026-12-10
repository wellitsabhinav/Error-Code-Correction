`timescale 1ps/1ps

module macro_liveness_tb;
  reg clk = 0;
  reg rstb = 0, ce = 0, we = 0;
  reg [7:0] addr = 0;
  reg [63:0] payload = 0;
  reg inject_bit_zero = 0;
  wire [71:0] encoded, stored;
  wire [71:0] write_word = encoded ^ {71'b0, inject_bit_zero};
  wire [7:0] syndrome;
  reg [7:0] delayed_syndrome;
  wire [63:0] immediate_data, misaligned_data;
  wire [2:0] immediate_flags, misaligned_flags;

  sram22_256x64m4w8 data_macro(clk, rstb, ce, we, 8'hff, addr,
                             write_word[63:0], stored[63:0]);
  sram22_256x8m8w1 ecc_macro(clk, rstb, ce, we, 8'hff, addr,
                            write_word[71:64], stored[71:64]);
  p3_sram_encoder encoder(payload, encoded);
  p3_syndrome check(stored, syndrome);
  p3_correct aligned(syndrome, stored[63:0], immediate_data, immediate_flags);
  p3_correct stale(delayed_syndrome, stored[63:0], misaligned_data, misaligned_flags);

  always #5000 clk = ~clk;
  always @(posedge clk) delayed_syndrome <= rstb ? syndrome : 8'b0;

  task automatic step(input reset_n, enable, write_enable, input [7:0] address,
                      input [63:0] value, input corrupt_bit_zero);
    @(negedge clk);
    {rstb, ce, we, addr, payload, inject_bit_zero} =
        {reset_n, enable, write_enable, address, value, corrupt_bit_zero};
    @(posedge clk);
    #1;
  endtask

  initial begin
    // Store an all-zero codeword with one flipped payload bit, then a clean word.
    step(1, 1, 1, 0, 0, 1);
    step(1, 1, 1, 1, 2, 0);

    step(1, 1, 0, 0, 0, 0);
    if (stored !== 72'd1 || syndrome !== 8'h07 ||
        immediate_data !== 64'd0 || immediate_flags !== 3'b110)
      $fatal(1, "First read failed SECDED correction");

    step(1, 1, 0, 1, 0, 0);
    if (syndrome !== 8'h00 || immediate_data !== 64'd2 || immediate_flags !== 3'b000)
      $fatal(1, "Second read did not return a clean word");
    if (delayed_syndrome !== 8'h07 || misaligned_data !== 64'd3 || misaligned_flags !== 3'b110)
      $fatal(1, "Expected prior syndrome to corrupt the next payload");
    $display("CONSECUTIVE_READS_PASS s_old=%02x s_new=%02x aligned=%0d misaligned=%0d",
             delayed_syndrome, syndrome, immediate_data, misaligned_data);

    step(1, 0, 0, 0, 0, 0);
    if (immediate_data !== 64'd2 || immediate_flags !== 3'b000)
      $fatal(1, "Idle changed the read response");
    step(1, 1, 1, 1, 16, 0);
    if (immediate_data !== 64'd2 || immediate_flags !== 3'b000)
      $fatal(1, "Write changed the read response");
    step(0, 1, 0, 0, 0, 0);
    if (immediate_data !== 64'd2 || immediate_flags !== 3'b000)
      $fatal(1, "Reset changed the read response");
    step(1, 1, 0, 1, 0, 0);
    if (immediate_data !== 64'd16 || immediate_flags !== 3'b000)
      $fatal(1, "Read after reset failed to recover the written word");
    $display("HOLD_PASS idle write reset");
    $finish;
  end
endmodule
