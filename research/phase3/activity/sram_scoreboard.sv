`timescale 1ps/1ps

module p3_sram_tb;
  localparam COUNT = `P3_CYCLES;
  localparam WARM = 257;
  reg clk = 0, rstb = 0, ce = 0, we = 0, expect_known;
  reg [7:0] addr;
  reg [63:0] payload_in;
  wire [63:0] payload_out;
  wire correction_applied, detected_uncorrectable;
  reg [63:0] expected;
  reg [138:0] vectors [0:COUNT+WARM-1];
  integer cycle, reads = 0, writes = 0;

  e0_sram22_top dut(.*);
  always #5000 clk = ~clk;

  initial begin
    addr = 0;
    payload_in = 0;
    $readmemh("vectors.hex", vectors);
    $dumpfile("gate.vcd");
    $dumpvars(0, dut);
    repeat (6) @(negedge clk);
    rstb = 1;
    for (cycle = 0; cycle < COUNT+WARM; cycle = cycle + 1) begin
      {ce, we, addr, payload_in, expect_known, expected} = vectors[cycle];
      @(posedge clk);
      #1;
      if (expect_known && ({correction_applied, detected_uncorrectable} !== 2'b00 ||
                           payload_out !== expected))
        $fatal(1, "SRAM data/flags mismatch at cycle %0d address %0d", cycle, addr);
      if (cycle >= WARM && ce) begin
        reads = reads + !we;
        writes = writes + we;
      end
      @(negedge clk);
    end
    #1;
    if (reads != `P3_READS || writes != `P3_WRITES)
      $fatal(1, "SRAM useful operation mismatch");
    $display("SCOREBOARD_PASS writes=%0d reads=%0d", writes, reads);
    $finish;
  end
endmodule
