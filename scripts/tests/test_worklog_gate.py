#!/usr/bin/env python3
"""Fixtures for the work-log evidence gate on ticket -> built.

Owner rule: work is recorded as a filled template (what changed per file,
decisions, verification), not a one-line note. advance-status refuses to
record a ticket built while planning/worklogs/<ticket>.md is missing or is
just the unfilled template — and the refusal names the template to copy.
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

BOARD = """### E9 — Fixture epic   [source: planning/prds/fixture.md]
Goal: exist   Status: building

- [ ] E9-T1 the widget — deps: [] — status: building
"""

WORKLOG = """# Work log — E9-T1

## What changed
- widget.txt — added the fixture widget and its empty-state handling

## Decisions made
none

## How it was verified
fixture sensors green
"""

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


def build_repo(tmp):
    for d in ("planning/boards", "planning/.state", "planning/worklogs",
              "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    with open(os.path.join(tmp, "planning", "boards", "fixture.md"), "w") as f:
        f.write(BOARD)
    for name in ("advance-status.py", "boards.py", "status.py", "plog.sh"):
        src = os.path.join(REPO, "scripts", name)
        if os.path.isfile(src):
            shutil.copy(src, os.path.join(tmp, "scripts", name))
    with open(os.path.join(tmp, "scripts", "sensors.sh"), "w") as f:
        f.write("#!/usr/bin/env bash\nexit 0\n")


def advance(tmp, *args):
    p = subprocess.run(
        [sys.executable, os.path.join(tmp, "scripts", "advance-status.py"),
         *args],
        capture_output=True, text=True,
        env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
    return p.returncode, p.stdout + p.stderr


print("worklog-gate fixtures\n")

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = advance(tmp, "E9-T1", "built")
    check("a missing work log refuses built", code != 0, out)
    check("the refusal names the template",
          "TEMPLATE.md" in out and "worklogs/E9-T1.md" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    src = os.path.join(REPO, "planning", "worklogs", "TEMPLATE.md")
    shutil.copy(src, os.path.join(tmp, "planning", "worklogs", "E9-T1.md"))
    code, out = advance(tmp, "E9-T1", "built")
    check("an unfilled copy of the template still refuses", code != 0, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    with open(os.path.join(tmp, "planning", "worklogs", "E9-T1.md"), "w") as f:
        f.write(WORKLOG)
    code, out = advance(tmp, "E9-T1", "built")
    check("a filled work log satisfies the gate", code == 0, out)
    with open(os.path.join(tmp, "planning", "boards", "fixture.md")) as f:
        check("and the ticket is recorded built", "status: built" in f.read())

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all worklog-gate fixtures pass")
