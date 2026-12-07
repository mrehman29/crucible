"""Minimal isolated unittest harness; emits a redacted machine-readable result."""

from __future__ import annotations

import argparse
import json
import sys
import unittest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tests", default="tests")
    parser.add_argument("--code", default=".")
    args = parser.parse_args()
    sys.path.insert(0, args.code)
    suite = unittest.defaultTestLoader.discover(args.tests)
    result = unittest.TestResult()
    suite.run(result)
    payload = {
        "tests": [
            {"id": str(test), "status": "fail", "exc_type": "failure"}
            for test, _ in result.failures
        ]
        + [{"id": str(test), "status": "error", "exc_type": "error"} for test, _ in result.errors],
        "counts": {
            "total": result.testsRun,
            "passed": result.testsRun - len(result.failures) - len(result.errors),
        },
    }
    print("CRUCIBLE_RESULT_BEGIN")
    print(json.dumps(payload, sort_keys=True))
    print("CRUCIBLE_RESULT_END")
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
