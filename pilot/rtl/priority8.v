// New study wrapper. Upstream priority_encoder.v retains its MIT license.
module priority8(input wire [7:0] input_word, output wire [11:0] output_word);
  wire valid;
  wire [2:0] encoded;
  wire [7:0] onehot;
  priority_encoder #(.WIDTH(8), .LSB_HIGH_PRIORITY(0)) impl (
    .input_unencoded(input_word), .output_valid(valid),
    .output_encoded(encoded), .output_unencoded(onehot));
  // The encoded and onehot ports are irrelevant when valid=0.
  // Canonicalize them so all 256 inputs have an explicit output contract.
  assign output_word = valid ? {valid, encoded, onehot} : 12'b0;
endmodule
