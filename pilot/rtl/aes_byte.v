// New study wrapper. Upstream aes_sbox.v retains its BSD-2-Clause license.
module aes_byte(input wire [7:0] input_word, output wire [7:0] output_word);
  wire [31:0] full_result;
  aes_sbox impl (.sboxw({24'b0,input_word}), .new_sboxw(full_result));
  assign output_word = full_result[7:0];
endmodule
