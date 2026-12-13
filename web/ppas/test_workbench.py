import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from workbench import macro_metadata, timing_report


CLI = Path(__file__).with_name("workbench.py")


@pytest.fixture
def scratch():
    parent = CLI.parents[2] / "tmp"
    parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ppas-test-", dir=parent) as directory:
        yield Path(directory)


def test_timing_reports_keep_setup_hold_and_missing_fields_distinct():
    log = "\n".join(("GREENS_SETUP", "   3.5 slack (MET)", "   2.75 slack (MET)", "GREENS_HOLD", " -0.1 slack (VIOLATED)",
                     "GREENS_TIMING_COMPLETE", "GREENS_SETUP_VIOLATIONS 0", "GREENS_HOLD_VIOLATIONS 1"))
    assert timing_report(log) == {"setupWnsNs": 2.75, "holdWnsNs": -0.1, "setupViolations": 0, "holdViolations": 1}
    assert timing_report("GREENS_SETUP\n1 slack (MET)\n")["holdWnsNs"] is None


def test_macro_binds_the_exact_cell_and_rejects_a_mismatched_liberty(scratch):
    lef = scratch / "macro.lef"
    lef.write_text("MACRO m\n SIZE 120 BY 80 ;\nEND m\n", encoding="utf8")
    liberty = scratch / "macro.lib"
    liberty.write_text('library (l) { cell ("m") {} }', encoding="utf8")
    spec = {"id": "compiled", "label": "Test views", "stack": "Example PDK", "cell": "m", "ports": "1R1W", "depth": 256, "width": 64}
    macro = macro_metadata(spec, lef, [liberty])
    assert (macro["widthUm"], macro["heightUm"], macro["ports"]) == (120, 80, "1R1W")
    liberty.write_text("library (l) { cell (other) {} }", encoding="utf8")
    with pytest.raises(ValueError, match="Liberty cell differs"):
        macro_metadata(spec, lef, [liberty])


@pytest.mark.skipif(shutil.which("yosys") is None, reason="Yosys is unavailable")
@pytest.mark.parametrize(("expression", "status"), [("(data + 4'h1) != data", "PROVED"), ("data == 4'h0", "COUNTEREXAMPLE")])
def test_formal_runs_yosys_and_preserves_a_counterexample(scratch, expression, status):
    rtl = scratch / "assertion.sv"
    rtl.write_text(f"module harness(input [3:0] data); always @* assert ({expression}); endmodule\n", encoding="utf8")
    out = scratch / "result"
    run = subprocess.run([sys.executable, str(CLI), "formal", "--rtl", str(rtl), "--top", "harness", "--out", str(out)],
                         capture_output=True, text=True, timeout=30)
    receipt = json.loads((out / "receipt.json").read_text(encoding="utf8"))
    assert receipt["status"] == status, (out / "tool.log").read_text(encoding="utf8")
    assert run.returncode == (0 if status == "PROVED" else 1)
    assert (receipt["counterexampleSha256"] is not None) == (status == "COUNTEREXAMPLE")
