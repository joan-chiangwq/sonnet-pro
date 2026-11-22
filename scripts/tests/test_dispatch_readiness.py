#!/usr/bin/env python3
"""Fixtures for the under-dispatch check.

Run: python3 scripts/tests/test_dispatch_readiness.py

Every hook in this harness catches an agent running too *early*. Nothing catches
one running too *late* — a ticket whose dependencies are all merged, sitting at
`planned` while its epic builds, breaks no rule and denies no tool call. It just
wastes wall-clock silently, and it surfaced only because the user asked why
parallelism looked low. These fixtures are what stop that being a one-off catch.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)


def build(tmp, tickets, epic_status="building"):
    """A throwaway project with one epic whose tickets have given states."""
    for d in ("planning/boards", "planning/prds", "planning/.state", "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    for f in ("status.py", "boards.py"):
        shutil.copy(os.path.join(SCRIPTS, f), os.path.join(tmp, "scripts", f))
    lines = [
        "# Board — test",
        "",
        "### E1 — Test   [source: planning/prds/01-test.md]",
        f"Goal: test   Status: {epic_status}",
        "",
    ]
    for tid, status, deps in tickets:
        d = ", ".join(deps)
        lines.append(f"- [ ] {tid} something — agent: backend — model: sonnet — deps: [{d}] — status: {status}")
    open(os.path.join(tmp, "planning/boards/01-test.md"), "w").write("\n".join(lines) + "\n")
    open(os.path.join(tmp, "planning/BOARD.md"), "w").write("# index\n")
    open(os.path.join(tmp, "planning/prds/01-test.md"), "w").write("# prd\n")
    open(os.path.join(tmp, "planning/.state/gates.json"), "w").write("{}")
    open(os.path.join(tmp, "planning/.state/bounces.json"), "w").write("{}")


def run(tmp):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    p = subprocess.run([sys.executable, os.path.join(tmp, "scripts/status.py")],
                       env=env, capture_output=True, text=True)
    return p.stdout


CASES = [
    # (name, tickets, epic_status, must_flag, must_not_flag)
    ("the real T7 case: deps merged, still planned, epic building",
     [("E1-T0", "built", []), ("E1-T6", "built", ["E1-T0"]),
      ("E1-T7", "planned", ["E1-T0", "E1-T6"])],
     "building", ["E1-T7"], []),

    ("a ticket with an unmet dependency is not flagged",
     [("E1-T0", "built", []), ("E1-T3", "building", ["E1-T0"]),
      ("E1-T12", "planned", ["E1-T0", "E1-T3"])],
     "building", [], ["E1-T12"]),

    ("one dep merged, one not — still blocked, not flagged",
     [("E1-T0", "built", []), ("E1-T3", "built", ["E1-T0"]), ("E1-T8", "planned", ["E1-T0"]),
      ("E1-T12", "planned", ["E1-T0", "E1-T3", "E1-T8"])],
     "building", ["E1-T8"], ["E1-T12"]),

    ("planned tickets are NOT waste before the epic starts building",
     [("E1-T0", "built", []), ("E1-T7", "planned", ["E1-T0"])],
     "plan-approved", [], ["E1-T7"]),

    ("a ticket already building is not flagged",
     [("E1-T0", "built", []), ("E1-T7", "building", ["E1-T0"])],
     "building", [], ["E1-T7"]),

    ("a ticket with no dependencies at all is ready the moment building starts",
     [("E1-T0", "built", []), ("E1-T9", "planned", [])],
     "building", ["E1-T9"], []),

    ("several idle at once are all named, not just the first",
     [("E1-T0", "built", []), ("E1-T4", "planned", ["E1-T0"]),
      ("E1-T5", "planned", ["E1-T0"]), ("E1-T9", "planned", ["E1-T0"])],
     "building", ["E1-T4", "E1-T5", "E1-T9"], []),
]


def main():
    failures = []
    for name, tickets, epic_status, must_flag, must_not in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            build(tmp, tickets, epic_status)
            out = run(tmp)
        flagged = "READY TO DISPATCH" in out
        ok = True
        for t in must_flag:
            if not (flagged and t in out.split("READY TO DISPATCH")[-1]):
                ok = False
        for t in must_not:
            tail = out.split("READY TO DISPATCH")[-1] if flagged else ""
            if t in tail:
                ok = False
        if must_flag and not flagged:
            ok = False
        if not must_flag and flagged:
            # Flagging something we did not expect is also a failure.
            ok = False
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            failures.append(name)

    # An unparseable ticket line must be reported, never silently skipped.
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp, [("E1-T0", "built", [])], "building")
        p = os.path.join(tmp, "planning/boards/01-test.md")
        open(p, "a").write("- [ ] E1-T99 a ticket line with no status field at all\n")
        out = run(tmp)
    ok = "could not be parsed" in out and "E1-T99" in out
    print(f"  {'PASS' if ok else 'FAIL'}  a malformed ticket line is reported, not skipped")
    if not ok:
        failures.append("malformed ticket line")

    print()
    if failures:
        print(f"{len(failures)} failed:", *failures, sep="\n  ", file=sys.stderr)
        sys.exit(1)
    print(f"all {len(CASES) + 1} dispatch-readiness fixtures pass")


if __name__ == "__main__":
    main()
