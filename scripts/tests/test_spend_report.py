#!/usr/bin/env python3
"""Fixtures for spend-report.py — dispatch tallies by model, per epic."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "spend-report.py")

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


LOG = """2026-08-24T10:00:00Z|hook|dispatch|E4-T0|engineering-builder-backend model=sonnet
2026-08-24T10:05:00Z|hook|dispatch|E4-T1|engineering-builder-backend model=opus
2026-08-24T10:06:00Z|hook|dispatch|E4-T2|engineering-builder-frontend model=sonnet
2026-08-24T10:07:00Z|hook|dispatch|E4|engineering-planner model=default
2026-08-24T10:08:00Z|hook|dispatch|E5-T0|engineering-builder-backend model=sonnet
2026-08-24T10:09:00Z|hook|deny|E5-T1|not a dispatch line
2026-08-24T10:10:00Z|hook|dispatch|E5-T1|engineering-builder-backend
"""


def run(tmp, *args):
    p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True,
                       text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
    return p.returncode, p.stdout + p.stderr


print("spend-report fixtures\n")

with tempfile.TemporaryDirectory() as tmp:
    os.makedirs(os.path.join(tmp, "planning", ".state"))
    with open(os.path.join(tmp, "planning", ".state", "pipeline.log"), "w") as f:
        f.write(LOG)

    code, out = run(tmp)
    check("all epics are tallied", code == 0 and "E4:" in out and "E5:" in out, out)
    check("the model mix is totalled", "1 opus" in out and "2 sonnet" in out, out)
    check("ticket dispatches roll up to their epic", "E4: 4 dispatch(es)" in out, out)
    check("a legacy line without model= reads as default",
          "default" in out.split("E5:")[1], out)
    check("deny lines are not counted", "E5: 2 dispatch(es)" in out, out)

    code, out = run(tmp, "E4")
    check("a single-epic view filters", "E4:" in out and "E5:" not in out, out)

with tempfile.TemporaryDirectory() as tmp:
    code, out = run(tmp)
    check("a missing log reports empty, not a crash", code == 0, out)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all spend-report fixtures pass")
