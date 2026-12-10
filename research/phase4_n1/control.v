module leakage_control(input A, B, output N, X, Y);
  sky130_fd_sc_hd__nand2_1 u_nand (.A(A), .B(B), .Y(N));
  sky130_fd_sc_hd__xor2_1  u_xor  (.A(A), .B(B), .X(X));
  sky130_fd_sc_hd__xnor2_1 u_xnor (.A(A), .B(B), .Y(Y));
endmodule
