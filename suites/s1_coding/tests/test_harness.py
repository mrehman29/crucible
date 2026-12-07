import subprocess
import sys
from pathlib import Path


def test_harness_output_has_no_assertion_text() -> None:
    harness = Path(__file__).parents[1] / "harness" / "run_unittests.py"
    result = subprocess.run(
        [sys.executable, str(harness), "--tests", "tests", "--code", str(harness.parent)],
        capture_output=True,
        text=True,
    )
    assert "CRUCIBLE_RESULT_BEGIN" in result.stdout
    assert "Traceback" not in result.stdout
