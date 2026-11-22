#!/usr/bin/env python3
# STACK ADAPTER FIXTURES — these tests exercise a stack-specific sensor and
# reference its toolchain by name; adapt alongside the script they pin.
"""Gate 2 refuses an approval whose own acceptance skeletons do not compile.

The last place in this pipeline where an agent marked its own homework. A
builder cannot reach `built` without a green sensor run; a planner cannot reach
`plan-approved` without a clean linter; the reviewer authored the acceptance
skeletons AND recorded its own verdict, checked by nothing.

Once that cost an outage: 45 committed E3b skeletons named symbols T0
had not declared yet, so `dart analyze` failed. Because `building -> built`
requires green sensors, EVERY epic was blocked from recording a merge for
twenty minutes — E3a's finished tickets included. The reviewer caught and fixed
it itself, unprompted, which is to its credit and is also exactly why the fix
belongs in the machine rather than in anyone's diligence.

The fixtures pin the behaviour AND the scoping, because a check that fails one
reviewer for another epic's red files would cause the very collateral blocking
it exists to prevent:

  - skeletons that compile  -> approval recorded
  - skeletons that do not   -> refused, with the remedy named
  - ANOTHER epic's broken skeletons -> this epic still approves
  - no acceptance directory (light path) -> approval recorded
  - Swift skeletons with no swift on PATH (pre-foundation) -> approval recorded

NapStop's acceptance skeletons are Python (data pipeline) or Swift (app
packages); the Python fixtures below need only the interpreter running them.

Run: python3 scripts/tests/test_skeleton_gate.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(REPO, "scripts", "advance-status.py")

BOARD = """# Board — Fixture

### E9 — Fixture epic   [source: planning/prds/fixture.md]
Goal: a fixture   Status: planned

<!-- contract-changes: none -->

- [ ] E9-T0 land the skeletons — deps: [] — status: planned
"""

# Python skeletons: `compileall` proves they parse. (It cannot see an
# undeclared name — that surfaces when T0 runs them red, which is the run the
# gate's evidence rule already demands.)
GOOD = """# A skeleton that compiles: the intent lives in the comment, the body is bare.
def test_e9_1():
    # E9-1 — given a deleted task, tapping Undo restores it unchanged.
    raise NotImplementedError("E9-1: not implemented")
"""

BAD = """# A skeleton left half-written — it does not even parse.
def test_e9_1(:
    composer = SubtaskComposer(
"""

SWIFT_SKELETON = "import XCTest\nfinal class E9Tests: XCTestCase {}\n"


def build(tmp, epic="E9", skeleton=None, other_epic_skeleton=None):
    for d in ("planning/boards", "planning/tests", "planning/.state", "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    with open(os.path.join(tmp, "planning", "boards", "fixture.md"), "w") as f:
        f.write(BOARD)
    # planned -> plan-approved requires the tests index to exist.
    with open(os.path.join(tmp, "planning", "tests", f"{epic}.md"), "w") as f:
        f.write("| id | behaviour | ticket | file |\n|---|---|---|---|\n")
    for name in ("advance-status.py", "boards.py", "status.py", "lint-plan.py",
                 "dependents.py"):
        src = os.path.join(REPO, "scripts", name)
        if os.path.isfile(src):
            shutil.copy(src, os.path.join(tmp, "scripts", name))
    if skeleton is not None:
        d = os.path.join(tmp, "test", "acceptance", epic)
        os.makedirs(d, exist_ok=True)
        name = "E9Tests.swift" if skeleton is SWIFT_SKELETON else "test_fixture.py"
        with open(os.path.join(d, name), "w") as f:
            f.write(skeleton)
    if other_epic_skeleton is not None:
        d = os.path.join(tmp, "test", "acceptance", "E8")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "test_other.py"), "w") as f:
            f.write(other_epic_skeleton)


def approve(tmp, epic="E9", path_without_dart=False):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    if path_without_dart:
        env["PATH"] = "/nonexistent"
    p = subprocess.run([sys.executable, os.path.join(tmp, "scripts", "advance-status.py"),
                        epic, "plan-approved"],
                       cwd=tmp, capture_output=True, text=True, env=env)
    return p.returncode, p.stdout + p.stderr


def board_status(tmp):
    with open(os.path.join(tmp, "planning", "boards", "fixture.md")) as f:
        for line in f:
            if line.startswith("Goal:"):
                return line.rsplit("Status:", 1)[1].strip()
    return None


results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:400]}")


HAS_DART = True  # Python fixtures: the interpreter running this test is the toolchain
print("skeleton-gate fixtures\n")

# 1. Compiling skeletons: the approval is recorded.
if HAS_DART:
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp, skeleton=GOOD)
        code, out = approve(tmp)
        check("compiling skeletons approve", code == 0, out)
        check("and the board advances", board_status(tmp) == "plan-approved",
              f"got {board_status(tmp)}")

# 2. THE point: skeletons that do not compile are refused.
if HAS_DART:
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp, skeleton=BAD)
        code, out = approve(tmp)
        check("non-compiling skeletons are refused", code == 1, out)
        check("the board is left un-advanced", board_status(tmp) == "planned",
              f"got {board_status(tmp)}")
        check("and the refusal names the remedy",
              "not implemented" in out and "test framework" in out, out)

# 3. Scoping: another epic's broken skeletons must not block this one.
if HAS_DART:
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp, skeleton=GOOD, other_epic_skeleton=BAD)
        code, out = approve(tmp)
        check("another epic's red skeletons do not block this approval",
              code == 0, out)

# 4. No acceptance directory (light path / tests elsewhere): unaffected.
with tempfile.TemporaryDirectory() as tmp:
    build(tmp, skeleton=None)
    code, out = approve(tmp)
    check("an epic with no acceptance directory approves", code == 0, out)

# 5. No toolchain yet (pre-foundation): the gate is vacuous, never a blocker.
with tempfile.TemporaryDirectory() as tmp:
    build(tmp, skeleton=SWIFT_SKELETON)
    code, out = approve(tmp, path_without_dart=True)
    check("Swift skeletons with no swift on PATH do not block the gate", code == 0, out)

# 6. Swift before the foundation ticket: no Package.swift, so the gate parses
#    the skeletons (`swiftc -parse`) instead of trying a package build that
#    cannot exist yet — which refused E1c's approval outright.
if shutil.which("swiftc"):
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp, skeleton=SWIFT_SKELETON)
        code, out = approve(tmp)
        check("Swift skeletons with no Package.swift approve on a clean parse",
              code == 0 and "swiftc -parse" in out, out)
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp, skeleton=SWIFT_SKELETON)
        with open(os.path.join(tmp, "test", "acceptance", "E9", "E9Tests.swift"), "a") as f:
            f.write("func broken( {\n")
        code, out = approve(tmp)
        check("Swift skeletons that do not parse are refused",
              code == 1 and board_status(tmp) == "planned", out)

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} skeleton-gate fixtures pass")
