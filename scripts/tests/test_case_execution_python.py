#!/usr/bin/env python3
"""Fixtures for verify-case-execution.py's Python adapter (the data pipeline).

Run: python3 scripts/tests/test_case_execution_python.py

Each fixture builds a throwaway project with a stand-in `run_tests.py` that
writes a chosen `[{id, outcome}]` report, then runs the real check against it.
What they pin: a case left `@pending` at `qa` fails (the leftover-marker shape
this check exists for); padded and unpadded ids are the same case; a missing
runner or report fails closed; Swift cases with no package fail closed.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(os.path.dirname(HERE), "verify-case-execution.py")

LEDGER = """| Id | Behaviour | Ticket | File |
|---|---|---|---|
| E9-1 | first | T0 | test_e9.py |
| E9-2 | second | T1 | test_e9.py |
"""
CASES = "def test_E9_1_first(): pass\ndef test_E9_02_second(): pass\n"


def runner_writing(report):
    """A stand-in run_tests.py: writes `report` to the --json path given."""
    return ("import json, sys\n"
            "out = sys.argv[sys.argv.index('--json') + 1]\n"
            f"json.dump({report!r}, open(out, 'w'))\n")


def project(tmp, report=None, with_runner=True, lang="python"):
    for d in ("planning/tests", "test/acceptance/E9", "Tools/data-pipeline"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    with open(os.path.join(tmp, "planning", "tests", "E9.md"), "w") as f:
        f.write(LEDGER)
    if lang in ("python", "both"):
        with open(os.path.join(tmp, "test", "acceptance", "E9", "test_e9.py"), "w") as f:
            f.write(CASES)
    if lang in ("swift", "both"):
        with open(os.path.join(tmp, "test", "acceptance", "E9", "E9Tests.swift"), "w") as f:
            f.write("import XCTest\n")
    if with_runner:
        with open(os.path.join(tmp, "Tools", "data-pipeline", "run_tests.py"), "w") as f:
            f.write(runner_writing(report if report is not None else []))


def check(tmp):
    env = {k: v for k, v in os.environ.items() if k != "HARNESS_CASE_RUNNER"}
    env["CLAUDE_PROJECT_DIR"] = tmp
    p = subprocess.run([sys.executable, CHECK, "E9"], capture_output=True,
                       text=True, env=env)
    return p.returncode, p.stdout + p.stderr


ALL_PASS = [{"id": "E9-1", "outcome": "passed"}, {"id": "E9-02", "outcome": "passed"}]
CASES_TABLE = [
    ("every case ran and passed (padded id matches)", 0, dict(report=ALL_PASS), "2/2"),
    ("a case still @pending at qa fails",
     1, dict(report=[ALL_PASS[0], {"id": "E9-2", "outcome": "skipped-pending"}]), "skipped"),
    ("a case that never ran fails", 1, dict(report=ALL_PASS[:1]), "never ran"),
    ("a failing case fails", 1,
     dict(report=[ALL_PASS[0], {"id": "E9-2", "outcome": "error"}]), "did not pass"),
    ("another epic's results are ignored", 1,
     dict(report=[{"id": "E8-1", "outcome": "passed"}]), "no results"),
    ("missing runner fails closed", 1, dict(with_runner=False), "missing"),
    ("Swift cases with no Package.swift fail closed", 1, dict(lang="swift"), "no Package.swift"),
    # E1d: Python data cases AND Swift app cases. Only one language used to
    # run, so the other's cases read as "never ran"; now both must run.
    ("an epic with both languages runs Swift too, even when Python is all green",
     1, dict(report=ALL_PASS, lang="both"), "no Package.swift"),
]


def main():
    failures = 0
    for name, want_code, kw, want_text in CASES_TABLE:
        with tempfile.TemporaryDirectory() as tmp:
            project(tmp, **kw)
            code, out = check(tmp)
        ok = code == want_code and want_text in out
        failures += not ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            print(f"        exit {code}; output: {out[-300:]}")
    print("\nall python case-execution fixtures pass" if not failures
          else f"\n{failures} python case-execution fixture(s) FAILED")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
