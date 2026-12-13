module ppas_hsiao_properties #(
    parameter integer FAULT_SET = 3
) (
    input wire [63:0] payload,
    input wire [1:0] fault_weight,
    input wire [6:0] first_bit,
    input wire [6:0] second_bit
);
    wire [71:0] codeword;
    wire [71:0] first_mask = 72'd1 << first_bit;
    wire [71:0] second_mask = 72'd1 << second_bit;
    wire [71:0] mask = fault_weight == 2'd1 ? first_mask :
                       fault_weight == 2'd2 ? first_mask ^ second_mask : 72'd0;
    wire [63:0] decoded;
    wire corrected, rejected;

    hsiao_secded_72_64_v1_encoder encoder(.data(payload), .codeword(codeword));
    hsiao_secded_72_64_v1_decoder decoder(
        .word(codeword ^ mask), .data_out(decoded),
        .correction_applied(corrected), .detected_uncorrectable(rejected)
    );

    always @* begin
        if ((FAULT_SET == 3 || FAULT_SET == 0) && fault_weight == 2'd0)
            assert(decoded == payload && !corrected && !rejected);
        if ((FAULT_SET == 3 || FAULT_SET == 1) && fault_weight == 2'd1 && first_bit < 7'd72)
            assert(decoded == payload && corrected && !rejected);
        if ((FAULT_SET == 3 || FAULT_SET == 2) && fault_weight == 2'd2 && first_bit < 7'd72 && second_bit < 7'd72 && first_bit != second_bit)
            assert(!corrected && rejected);
    end
endmodule
