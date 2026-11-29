from collections import Counter
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import digest
from formal import prove_service, qualify
from matrix import balanced, hamming, minimum, systematic
from power import trim_window
from rtl import construct, emit
from scripts.gate04.generate_traces import hsiao_rows, secded_encode
from workload import IDLE, OP_CLASSES, development_batches, materialize, workload


@pytest.fixture
def tmp_path():
    scratch = Path(__file__).resolve().parents[3] / "tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="phase3_test_", dir=scratch) as path:
        yield Path(path)


def test_existing_hamming_wire_positions_match_on_every_basis_vector():
    code = hamming(64)
    assert all(code.encode(1 << i) == secded_encode(1 << i) for i in range(64))
    assert code.properties()["minimum_distance_exact"] == 4


def test_existing_hsiao_stored_codewords_match_on_every_basis_vector():
    assert minimum(64).generator == tuple(hsiao_rows())


@pytest.mark.parametrize("k, r", [(32, 7), (64, 8)])
def test_systematic_and_same_code_basis(k, r):
    code = balanced(k)
    assert code.r == r
    props = code.properties()
    assert props["matrix_rank"] == r
    if k == 64:
        assert props["row_weights"] == [27] * 8
        assert props["matrix_weight"] == 216
    for basis in ("identity", "parity_preserving"):
        proof = prove_service(code, basis)
        assert proof["single_mask_count"] == k + r
        assert proof["double_mask_count"] == (k + r) * (k + r - 1) // 2
    with pytest.raises(ValueError, match="Invalid SECDED"):
        systematic("duplicate", (7, 7), r).validate()


@pytest.mark.parametrize("architecture, mode, locator, basis", [
    ("concurrent", "cse", "factored", "parity_preserving"),
    ("isolated", "direct", "compare", "identity"),
    ("shared", "activity", "factored", "identity"),
    ("input_cuts", "direct", "compare", "identity"),
    ("syndrome_cuts", "cse", "compare", "identity"),
    ("output_retimed", "direct", "factored", "identity"),
])
def test_emitted_rtl_is_deterministic_and_formally_qualified(tmp_path, architecture, mode, locator, basis):
    if shutil.which("yosys") is None:
        pytest.skip("Yosys executable unavailable")
    code = minimum(32)
    batches = development_batches(count=16, width=32)
    c = construct(code, mode, locator, batches, architecture=architecture, basis=basis)
    repeated = construct(code, mode, locator, batches, architecture=architecture, basis=basis)
    assert c.identity == repeated.identity
    assert emit(c) == emit(repeated)
    receipt = qualify(c, tmp_path)
    assert receipt["status"] == "PASS", receipt
    assert qualify(c, tmp_path) == receipt


def test_mixed_traces_share_operation_multiset_and_exact_matching_vectors(tmp_path):
    code = balanced(64)
    one = tuple(workload(code, "mix_interleaved", 32, exclusive=True))
    two = tuple(workload(code, "mix_blocked", 32, exclusive=True))
    assert Counter(one) == Counter(two)
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    lhs = materialize(code, one, first, 10_000, True)
    rhs = materialize(code, two, second, 10_000, True)
    assert lhs["operations"] == rhs["operations"]
    assert set(lhs["operations"]) == set(OP_CLASSES)
    assert lhs["expected_reads"] + lhs["expected_writes"] + lhs["operations"][IDLE] == 32
    assert lhs["transition_counts"] != rhs["transition_counts"]
    assert digest(first / "primary.vcd") != digest(second / "primary.vcd")


def test_original_rtl_compiles_in_its_verilog_dialect(tmp_path):
    compiler = shutil.which("iverilog")
    if compiler is None:
        pytest.skip("Icarus executable unavailable")
    candidate = construct(minimum(32), "cse", "factored", development_batches(count=16, width=32))
    rtl = tmp_path / "codec.v"
    rtl.write_text(emit(candidate)[0], encoding="ascii")
    result = subprocess.run([compiler, "-g2005", "-s", "p3_codec", "-o", "codec.vvp", rtl.name],
                            cwd=tmp_path, capture_output=True, text=True, check=False, timeout=30)
    if " " in compiler and "not recognized as an internal or external command" in result.stderr:
        pytest.skip("Native Icarus driver failed to quote its helper path")
    assert result.returncode == 0, result.stdout + result.stderr


def test_observation_window_includes_boundary_state(tmp_path):
    from power import parse_vcd
    trace = tmp_path / "trace.vcd"
    window = tmp_path / "window.vcd"
    trace.write_text(
        "$timescale 1ps $end\n$scope module dut $end\n$var wire 1 ! clk_i $end\n"
        "$upscope $end\n$enddefinitions $end\n#0\nx!\n#5\n0!\n#10\n1!\n"
        "#15\n0!\n#20\n1!\n",
        encoding="ascii",
    )
    trim_window(trace, window, 10, 20)
    with window.open() as stream:
        observed = parse_vcd(stream, 0, 10)["signals"][0]
    assert observed["binary_transitions"] == 1
    assert observed["durations_ps"] == {"0": 5, "1": 5, "x": 0, "z": 0}
