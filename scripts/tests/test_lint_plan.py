#!/usr/bin/env python3
"""Fixtures for the build-plan linter.

Run: python3 scripts/tests/test_lint_plan.py

The linter exists because E2 bounced twice on findings a script could have
caught. Its most important check is L2 — every dependent of a declared contract
change must be named in the plan — so that is what these fixtures pin hardest,
including the case that actually happened: a released *test* file that keeps
compiling after the change and only goes red when it runs.

Each case builds a throwaway repo and runs the linter against it with
CLAUDE_PROJECT_DIR pointed there, so nothing touches the real tree or its logs.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
LINTER = os.path.join(SCRIPTS, "lint-plan.py")

CLEAN, FINDING = "clean", "finding"


def board(contract_decl, plan_body, tickets):
    return f"""# Board — 09 Fixture

### E9 — Fixture   [source: planning/prds/09-fixture.md]
Goal: exercise the linter   Status: planned

{contract_decl}

{tickets}

## Build plan — E9

{plan_body}
"""


def scenario(tmp, contract_decl, plan_body, tickets, sources):
    os.makedirs(os.path.join(tmp, "planning", "boards"), exist_ok=True)
    for rel, text in sources.items():
        full = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(tmp, "planning", "boards", "09-fixture.md"),
              "w", encoding="utf-8") as f:
        f.write(board(contract_decl, plan_body, tickets))


TICKETS_OK = (
    "- [ ] E9-T0 wire the cases — agent: backend — model: opus — deps: [] — status: planned\n"
    "- [ ] E9-T1 build it — agent: frontend — model: sonnet — deps: [E9-T0] — status: planned"
)
TICKETS_CYCLE = (
    "- [ ] E9-T0 one — agent: backend — model: opus — deps: [E9-T1] — status: planned\n"
    "- [ ] E9-T1 two — agent: backend — model: opus — deps: [E9-T0] — status: planned"
)
# One engineer, one model: a ticket with no routing fields is the normal shape.
TICKETS_UNROUTED = (
    "- [ ] E9-T0 wire the cases — deps: [] — status: planned"
)
TICKETS_GHOST_DEP = (
    "- [ ] E9-T0 wire the cases — agent: backend — model: opus — deps: [E9-T7] — status: planned"
)

# A released widget test that asserts on the symbol's *behaviour*. It keeps
# compiling after a contract change and fails only at run time — the exact shape
# of E2's second bounce, and the reason a `grep switch` sweep felt exhaustive
# and was not.
RUNTIME_DEPENDENT = {
    "lib/shell/app_root.dart": "class AuthSlotMode { static const signIn = 1; }\n",
    "test/acceptance/shell_test.dart": "expect(slot.mode, AuthSlotMode.signIn);\n",
}

CASES = [
    (CLEAN, "no contract changes declared, nothing to chase",
     "<!-- contract-changes: none -->", "A plan with no released-code changes.",
     TICKETS_OK, {}),

    (FINDING, "a declared change whose runtime dependent the plan never mentions",
     "<!-- contract-changes: AuthSlotMode -->",
     "The plan discusses lib/shell/app_root.dart and nothing else.",
     TICKETS_OK, RUNTIME_DEPENDENT),

    (CLEAN, "the same change, with every dependent named",
     "<!-- contract-changes: AuthSlotMode -->",
     "Owned by E9-T0: lib/shell/app_root.dart and test/acceptance/shell_test.dart.",
     TICKETS_OK, RUNTIME_DEPENDENT),

    (FINDING, "no contract-changes declaration at all",
     "", "A plan that never says what it changes.", TICKETS_OK, {}),

    (FINDING, "a declared symbol that matches nothing (typo guard)",
     "<!-- contract-changes: AuthSlotMdoe -->", "Typo in the declaration.",
     TICKETS_OK, RUNTIME_DEPENDENT),

    (FINDING, "a citation pointing past the end of a real file",
     "<!-- contract-changes: none -->",
     "See lib/shell/app_root.dart:900 for the switch.",
     TICKETS_OK, RUNTIME_DEPENDENT),

    (FINDING, "a citation to a file that does not exist",
     "<!-- contract-changes: none -->",
     "See lib/nope/missing.dart:12 for the details.", TICKETS_OK, {}),

    (FINDING, "a ticket dependency cycle",
     "<!-- contract-changes: none -->", "Plan body.", TICKETS_CYCLE, {}),

    (FINDING, "a dependency on a ticket nobody declares",
     "<!-- contract-changes: none -->", "Plan body.", TICKETS_GHOST_DEP, {}),

    (CLEAN, "tickets with no agent/model routing fields (single engineer)",
     "<!-- contract-changes: none -->", "Plan body.", TICKETS_UNROUTED, {}),
]


def main():
    failures = []
    for expected, name, decl, body, tickets, sources in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            scenario(tmp, decl, body, tickets, sources)
            env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
            p = subprocess.run([sys.executable, LINTER, "E9"],
                               capture_output=True, text=True, env=env, cwd=tmp)
            actual = FINDING if p.returncode == 1 else CLEAN
        ok = actual == expected
        print(f"  {'PASS' if ok else 'FAIL'}  [{expected:<7}] {name}")
        if not ok:
            failures.append(f"{name}: expected {expected}, got {actual}\n{p.stdout}")

    # --- sub-epic seam (L7) and mega-ticket (L8) scenarios ------------------
    SUB_BOARD = """# Board — 09 Fixture

### E9a — First half   [source: planning/prds/09-fixture.md]
Goal: first   Status: planned
<!-- contract-changes: none -->

- [ ] E9a-T0 wire the cases — agent: backend — model: opus — deps: [] — status: planned

## Build plan — E9a

First half plan.

### E9b — Later half   [source: planning/prds/09-fixture.md]
Goal: later   Status: planned
<!-- contract-changes: none -->
{seam}

- [ ] E9b-T0 wire the cases — agent: backend — model: opus — deps: [] — status: planned{files}

## Build plan — E9b

Later half plan.
"""
    SUB_CASES = [
        (FINDING, "a later sub-epic with no seam declaration", "", ""),
        (CLEAN, "a declared seam is clean",
         "<!-- seam: needs from E9a: AuthSession, login() -->", ""),
        (CLEAN, "seam: none is an explicit claim and passes",
         "<!-- seam: none -->", ""),
        (FINDING, "a mega-ticket past the file bound is flagged",
         "<!-- seam: none -->",
         "\n      files: [" + ", ".join(f"lib/f{i}.txt" for i in range(11)) + "]"),
        (CLEAN, "a bounded file set passes",
         "<!-- seam: none -->", "\n      files: [lib/a.txt, lib/b.txt]"),
    ]
    for expected, name, seam, files in SUB_CASES:
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "planning", "boards"), exist_ok=True)
            with open(os.path.join(tmp, "planning", "boards", "09-fixture.md"),
                      "w", encoding="utf-8") as fh:
                fh.write(SUB_BOARD.format(seam=seam, files=files))
            env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
            p = subprocess.run([sys.executable, LINTER, "E9b"],
                               capture_output=True, text=True, env=env, cwd=tmp)
            actual = FINDING if p.returncode == 1 else CLEAN
        ok = actual == expected
        print(f"  {'PASS' if ok else 'FAIL'}  [{expected:<7}] {name}")
        if not ok:
            failures.append(f"{name}: expected {expected}, got {actual}\n{p.stdout}")

    print()
    if failures:
        print(f"{len(failures)} of {len(CASES)} failed:", file=sys.stderr)
        for f in failures:
            print(f"  {f}", file=sys.stderr)
        sys.exit(1)
    print("all plan-linter fixtures pass")


if __name__ == "__main__":
    main()
