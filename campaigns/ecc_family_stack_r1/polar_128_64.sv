// Fixed k=64 polar-transform candidate for the GREENS codec study.
module family_polar_transform128 (
  input  wire [127:0] u_i,
  output wire [127:0] x_o
);
  wire [127:0] level [0:7];
  assign level[0] = u_i;
  for (genvar stage = 0; stage < 7; stage = stage + 1) begin : g_stage
    localparam integer STRIDE = 1 << stage;
    for (genvar bit_index = 0; bit_index < 128; bit_index = bit_index + 1) begin : g_position
      if ((bit_index & STRIDE) == 0)
        assign level[stage+1][bit_index] = level[stage][bit_index] ^ level[stage][bit_index | STRIDE];
      else
        assign level[stage+1][bit_index] = level[stage][bit_index];
    end
  end
  assign x_o = level[7];
endmodule

module family_polar_core (
  input  wire [63:0]  data_i,
  input  wire [127:0] received_i,
  output wire [127:0] encoded_o,
  output wire [63:0]  data_o,
  output wire        detected_o,
  output wire        corrected_o,
  output wire        uncorrectable_o
);
  localparam [127:0] FROZEN = 128'h000000010007177f01171fff7fffffff;
  wire [127:0] embedded, decoded, candidate_error;
  wire [6:0] location;

  function automatic integer information_before(input integer position);
    integer count, i;
    begin
      count = 0;
      for (i = 0; i < position; i = i + 1)
        if (!FROZEN[i]) count = count + 1;
      information_before = count;
    end
  endfunction

  family_polar_transform128 u_encode (.u_i(embedded), .x_o(encoded_o));
  family_polar_transform128 u_inverse (.u_i(received_i), .x_o(decoded));
  for (genvar bit_index = 0; bit_index < 7; bit_index = bit_index + 1) begin : g_location
    assign location[bit_index] = decoded[1 << bit_index];
  end

  for (genvar i = 0; i < 128; i = i + 1) begin : g_position
    localparam [6:0] POSITION = i;
    // Row location of F^(tensor 7) has ones at exactly its subset indices.
    assign candidate_error[i] = (location & POSITION) == POSITION;
    if (FROZEN[i]) begin : g_frozen
      assign embedded[i] = 1'b0;
    end else begin : g_information
      localparam integer PAYLOAD_INDEX = information_before(i);
      assign embedded[i] = data_i[PAYLOAD_INDEX];
      assign data_o[PAYLOAD_INDEX] = decoded[i] ^ (corrected_o && candidate_error[i]);
    end
  end

  assign detected_o = |(decoded & FROZEN);
  assign corrected_o = decoded[0] && (((decoded ^ candidate_error) & FROZEN) == 0);
  assign uncorrectable_o = detected_o && !corrected_o;
endmodule

module family_polar_bec_128_64 (
  input  logic         clk_i,
  input  logic         rst_ni,
  input  logic         valid_i,
  input  logic [63:0]  enc_data_i,
  input  logic [127:0] dec_codeword_i,
  output logic         enc_valid_o,
  output logic [127:0] enc_codeword_o,
  output logic         dec_valid_o,
  output logic [63:0]  dec_data_o,
  output logic [127:0] dec_codeword_echo_o,
  output logic         dec_detected_o,
  output logic         dec_corrected_o,
  output logic         dec_uncorrectable_o
);
  logic valid_q;
  logic [63:0] enc_payload_q, dec_data_d;
  logic [127:0] dec_word_q, enc_word_d;
  logic detected_d, corrected_d, uncorrectable_d;
  family_polar_core u_codec (.data_i(enc_payload_q), .received_i(dec_word_q), .encoded_o(enc_word_d),
                            .data_o(dec_data_d), .detected_o(detected_d), .corrected_o(corrected_d),
                            .uncorrectable_o(uncorrectable_d));

  always_ff @(posedge clk_i) begin
    if (!rst_ni) begin
      valid_q <= 1'b0;
      enc_payload_q <= '0;
      dec_word_q <= '0;
      enc_valid_o <= 1'b0;
      dec_valid_o <= 1'b0;
      enc_codeword_o <= '0;
      dec_data_o <= '0;
      dec_codeword_echo_o <= '0;
      dec_detected_o <= 1'b0;
      dec_corrected_o <= 1'b0;
      dec_uncorrectable_o <= 1'b0;
    end else begin
      valid_q <= valid_i;
      enc_payload_q <= enc_data_i;
      dec_word_q <= dec_codeword_i;
      enc_valid_o <= valid_q;
      dec_valid_o <= valid_q;
      enc_codeword_o <= enc_word_d;
      dec_data_o <= dec_data_d;
      dec_codeword_echo_o <= dec_word_q;
      dec_detected_o <= detected_d;
      dec_corrected_o <= corrected_d;
      dec_uncorrectable_o <= uncorrectable_d;
    end
  end
endmodule
