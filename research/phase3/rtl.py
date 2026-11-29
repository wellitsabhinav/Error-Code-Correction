"""Generate registered SECDED architectures from verified linear forms."""

from dataclasses import dataclass
from functools import cached_property
import hashlib
import json

from graph import Graph, build
from matrix import transform, transition_signatures


@dataclass(frozen=True)
class Candidate:
    code: object
    graph: str
    locator: str
    encoder: Graph
    syndrome: Graph
    architecture: str = "concurrent"
    basis: str = "identity"

    @property
    def latency(self):
        return 3 if self.architecture in ("input_cuts", "syndrome_cuts") else 1

    @property
    def exclusive(self):
        return self.architecture in ("exclusive", "isolated", "shared")

    @cached_property
    def identity(self):
        definition = (self.code.code_id, self.graph, self.locator, self.architecture, self.basis,
                      self.encoder.gates, self.encoder.outputs, self.syndrome.gates, self.syndrome.outputs)
        return "p3-" + hashlib.sha256(json.dumps(definition).encode()).hexdigest()[:20]


def construct(code, graph, locator, batches, *, architecture="concurrent", basis="identity"):
    if architecture == "shared" and basis != "identity":
        raise ValueError("Shared encoder/syndrome requires the systematic basis")
    enc = tuple(transition_signatures(batch, code.k) for batch in batches)
    dec = tuple(transition_signatures(
        [sum((word >> p & 1) << i for i, p in enumerate(code.wire_positions)) for word in
         (code.encode(payload) for payload in batch)], code.n) for batch in batches)
    data_mask = (1 << code.k) - 1
    encoder = build(code.k, [mask & data_mask for mask in code.forms()], graph, enc)
    if architecture == "shared":
        roots = tuple(token if token < code.k else token + code.r for token in encoder.outputs)
        shift = lambda token: token if token < code.k else token + code.r
        gates = tuple((shift(a), shift(b)) for a, b in encoder.gates)
        syndrome = Graph(code.n, gates + tuple((root, code.k + i) for i, root in enumerate(roots)),
                         tuple(range(code.n + len(gates), code.n + len(gates) + code.r)))
    else:
        syndrome = build(code.n, code.forms(basis), graph, dec)
    return Candidate(code, graph, locator, encoder, syndrome, architecture, basis)


def expression(index, width, operand, prefix):
    return f"{operand}[{index}]" if index < width else f"{prefix}{index}"


def linear_module(name, graph, operand):
    def ref(token):
        return expression(token, graph.width, operand, "x")

    lines = [f"module {name}(input [{graph.width-1}:0] {operand}, output [{len(graph.outputs)-1}:0] q);"]
    lines.extend(f"  wire x{i} = {ref(a)} ^ {ref(b)};"
                 for i, (a, b) in enumerate(graph.gates, graph.width))
    lines.extend(f"  assign q[{i}] = {ref(token)};" for i, token in enumerate(graph.outputs))
    return lines + ["endmodule", ""]


def location_module(candidate):
    code = candidate.code
    columns = [transform(column, candidate.basis) for column in code.columns]
    lines = [f"module p3_correct(input [{code.r-1}:0] syndrome, input [{code.k-1}:0] raw,",
             f"                  output [{code.k-1}:0] data, output [2:0] flags);",
             f"  wire [{code.n-1}:0] matches;"]
    if candidate.locator == "factored":
        low = code.r // 2
        high = code.r - low
        low_mask = (1 << low) - 1
        for part, width, values, operand in (
            ("lo", low, {c & low_mask for c in columns}, f"syndrome[{low-1}:0]"),
            ("hi", high, {c >> low for c in columns}, f"syndrome[{code.r-1}:{low}]"),
        ):
            for value in sorted(values):
                lines.append(f"  wire {part}{value} = {operand} == {width}'h{value:x};")
        equations = [f"lo{column & low_mask} & hi{column >> low}" for column in columns]
    elif candidate.locator == "compare":
        equations = [f"syndrome == {code.r}'h{column:x}" for column in columns]
    else:
        raise ValueError(f"Unknown syndrome locator {candidate.locator}")
    lines.extend(f"  assign matches[{i}] = {equation};" for i, equation in enumerate(equations))
    lines.extend((f"  assign data = raw ^ matches[{code.k-1}:0];",
                  "  assign flags[2] = |syndrome;", "  assign flags[1] = |matches;",
                  "  assign flags[0] = flags[2] & ~flags[1];", "endmodule", ""))
    return lines


def vector(source, positions):
    return "{" + ", ".join(f"{source}[{bit}]" for bit in reversed(positions)) + "}"


def transform_blocks(code, *, enc, rx, enc_word, syn, shared=None):
    """Instantiate the linear circuit with explicit wire-layout adaptation."""
    enc_parity = enc_word + "_parity"
    lines = [f"  wire [{code.r-1}:0] {enc_parity};",
             f"  wire [{code.n-1}:0] {enc_word};", f"  wire [{code.r-1}:0] {syn};"]
    if shared is None:
        lines.extend((f"  p3_parity par_{enc_word}({enc}, {enc_parity});",
                      f"  p3_syndrome syn_{syn}({vector(rx, code.wire_positions)}, {syn});"))
    else:
        read_payload = vector(rx, code.data_positions)
        write_select, enc = shared, f"{enc_word}_mux"
        lines.extend((f"  wire [{code.k-1}:0] {enc} = {write_select} ? enc_q : {read_payload};",
                      f"  p3_parity par_{enc_word}({enc}, {enc_parity});",
                      f"  assign {syn} = {enc_parity} ^ {vector(rx, code.check_positions)};"))
    lines.extend(f"  assign {enc_word}[{wire}] = {enc}[{bit}];"
                 for bit, wire in enumerate(code.data_positions))
    lines.extend(f"  assign {enc_word}[{wire}] = {enc_parity}[{bit}];"
                 for bit, wire in enumerate(code.check_positions))
    return lines


def correction_blocks(code, rx, syndrome, data="decoded", flags="flags"):
    return [f"  wire [{code.k-1}:0] {data};", f"  wire [2:0] {flags};",
            f"  p3_correct fix_{data}({syndrome}, {vector(rx, code.data_positions)}, {data}, {flags});"]


def ports(candidate):
    code = candidate.code
    inputs = {"clk_i": 1, "rst_ni": 1, "valid_i": 1}
    if candidate.exclusive:
        inputs["write_i"] = 1
    inputs.update({"enc_data_i": code.k, "dec_codeword_i": code.n})
    outputs = {"enc_valid_o": 1, "enc_codeword_o": code.n, "dec_valid_o": 1, "dec_data_o": code.k,
               "dec_codeword_echo_o": code.n, "dec_detected_o": 1, "dec_corrected_o": 1, "dec_uncorrectable_o": 1}
    return inputs, outputs


def declared(kind, name, width):
    return f"{kind} [{width-1}:0] {name}" if width > 1 else f"{kind} {name}"


def emit(candidate):
    code = candidate.code
    retimed = candidate.architecture == "output_retimed"
    lines = linear_module("p3_parity", candidate.encoder, "data")
    lines += linear_module("p3_syndrome", candidate.syndrome, "word")
    lines += location_module(candidate)
    inputs, outputs = ports(candidate)
    combinational_outputs = {"dec_data_o", "dec_detected_o", "dec_corrected_o", "dec_uncorrectable_o"} if retimed else set()
    declarations = [declared("input", name, width) for name, width in inputs.items()]
    declarations += [declared("output wire" if name in combinational_outputs else "output reg", name, width)
                     for name, width in outputs.items()]
    lines.append("module p3_codec(\n  " + ",\n  ".join(declarations) + "\n);")

    capture = {"enc_q": (code.k, "enc_data_i"), "rx_q": (code.n, "dec_codeword_i"),
               "valid_q": (1, "valid_i")}
    if candidate.exclusive:
        capture["write_q"] = (1, "write_i")
    if candidate.architecture in ("isolated", "shared"):
        capture.update({"enc_q": (code.k, "valid_i && write_i ? enc_data_i : 0"),
                        "rx_q": (code.n, "valid_i && !write_i ? dec_codeword_i : 0")})

    enc, rx, valid = "enc_q", "rx_q", "valid_q"
    if candidate.latency == 3:
        capture.update({"valid_1": (1, "valid_q"), "valid_2": (1, "valid_1")})
        valid = "valid_2"
    if candidate.architecture == "input_cuts":
        capture.update({"enc_1": (code.k, enc), "rx_1": (code.n, rx), "enc_2": (code.k, "enc_1"),
                        "rx_2": (code.n, "rx_1")})
        enc, rx = "enc_2", "rx_2"

    logic = transform_blocks(code, enc=enc, rx=rx, enc_word="encoded", syn="syndrome",
                             shared="write_q" if candidate.architecture == "shared" else None)
    result = ("encoded", "decoded", "flags")
    if candidate.architecture == "syndrome_cuts":
        capture.update({"encoded_1": (code.n, "encoded"), "syndrome_1": (code.r, "syndrome"),
                        "rx_1": (code.n, "rx_q"), "encoded_2": (code.n, "encoded_1"),
                        "decoded_2": (code.k, "decoded"), "flags_2": (3, "flags")})
        logic += correction_blocks(code, "rx_1", "syndrome_1")
        result = ("encoded_2", "decoded_2", "flags_2")
    elif retimed:
        capture["syndrome_out"] = (code.r, "syndrome")
        logic += correction_blocks(code, "dec_codeword_echo_o", "syndrome_out")
        logic += ["  assign dec_data_o = decoded;",
                  "  assign {dec_detected_o, dec_corrected_o, dec_uncorrectable_o} = flags;"]
    else:
        logic += correction_blocks(code, rx, "syndrome")
    enc_valid = valid + " & write_q" if candidate.exclusive else valid
    dec_valid = valid + " & ~write_q" if candidate.exclusive else valid
    updates = {name: value for name, (_, value) in capture.items()}
    updates.update({"enc_valid_o": enc_valid, "dec_valid_o": dec_valid,
                    "enc_codeword_o": result[0], "dec_data_o": result[1], "dec_codeword_echo_o": "rx_q",
                    "dec_detected_o": result[2] + "[2]", "dec_corrected_o": result[2] + "[1]",
                    "dec_uncorrectable_o": result[2] + "[0]"})
    for name in combinational_outputs:
        del updates[name]
    lines.extend(f"  {declared('reg', name, width)};" for name, (width, _) in capture.items())
    lines.extend(logic)
    lines.extend(("  always @(posedge clk_i) begin", "    if (!rst_ni) begin"))
    lines.extend(f"      {name} <= 0;" for name in updates)
    lines.append("    end else begin")
    lines.extend(f"      {name} <= {value};" for name, value in updates.items())
    lines.extend(("    end", "  end", "endmodule", ""))
    clocked_outputs = sum(width for name, width in outputs.items() if name not in combinational_outputs)
    return "\n".join(lines), sum(width for width, _ in capture.values()) + clocked_outputs
