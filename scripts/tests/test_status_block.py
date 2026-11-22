#!/usr/bin/env python3
"""Fixtures for the generated status block in planning/BOARD.md.

Run: python3 scripts/tests/test_status_block.py

The block is the one place a fact about pipeline state is duplicated outside the
ledgers, so it earns tests: it must be regenerated wholesale (never patched),
idempotent, and incapable of damaging the hand-written parts of the board around
it. It runs against a temporary copy of the project — never the real board.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
ROOT = os.path.dirname(SCRIPTS)

BOARD_BEFORE = """# BOARD.md — conventions

Hand-written intro that must survive.

## Live state

## Ticket format

```
Goal: <one line>   Status: draft | planned
```

Trailing hand-written section.
"""

FEATURE_BOARD = """# Board — 01 test

### E1 — Platform Foundation   [source: planning/prds/01-foundation.md]
Goal: stand it up   Status: draft

- [ ] E1-T0 wire tests — deps: [] — status: planned
- [ ] E1-T1 identity — deps: [E1-T0] — status: building
"""


def build_fixture(tmp):
    """A minimal project tree: one PRD, one feature board, one gate ledger."""
    for d in ("planning/boards", "planning/prds", "planning/.state", "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    for f in ("status.py", "boards.py"):
        shutil.copy(os.path.join(SCRIPTS, f), os.path.join(tmp, "scripts", f))
    open(os.path.join(tmp, "planning/BOARD.md"), "w").write(BOARD_BEFORE)
    open(os.path.join(tmp, "planning/boards/01-foundation.md"), "w").write(FEATURE_BOARD)
    open(os.path.join(tmp, "planning/prds/01-foundation.md"), "w").write("# prd")
    open(os.path.join(tmp, "planning/prds/02-accounts.md"), "w").write("# prd")
    open(os.path.join(tmp, "planning/.state/gates.json"), "w").write(
        '{"01-foundation": {"confirmed": "2026-07-25T00:00:00Z", "gate1": "approved"}}')
    open(os.path.join(tmp, "planning/.state/bounces.json"), "w").write(
        '{"01-foundation": 2}')


def gen(tmp):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    subprocess.run([sys.executable, os.path.join(tmp, "scripts/status.py"),
                    "--write", "--quiet"], env=env, capture_output=True, text=True, check=True)
    return open(os.path.join(tmp, "planning/BOARD.md")).read()


def main():
    failures = []

    def check(name, cond):
        print(f"  {'PASS' if cond else 'FAIL'}  {name}")
        if not cond:
            failures.append(name)

    with tempfile.TemporaryDirectory() as tmp:
        build_fixture(tmp)
        once = gen(tmp)

        check("hand-written intro survives", "Hand-written intro that must survive." in once)
        check("trailing hand-written section survives", "Trailing hand-written section." in once)
        check("ticket-format block survives", "Goal: <one line>   Status: draft | planned" in once)
        check("block is inserted with both markers",
              "STATUS:BEGIN" in once and "STATUS:END" in once)
        check("derived epic status appears", "| draft |" in once)
        check("ticket counts are derived, not typed",
              "1 building, 1 planned" in once)
        check("gate ledger is read", "approved" in once)
        check("bounce cap is called out", "2 (capped)" in once)
        check("PRD with no epic shows as not drafted", "not drafted" in once)
        check("feature board is linked", "boards/01-foundation.md" in once)

        twice = gen(tmp)
        check("regeneration is idempotent", once == twice)

        # A stale hand-edit inside the block must be overwritten, not merged.
        board = os.path.join(tmp, "planning/BOARD.md")
        open(board, "w").write(twice.replace("| draft |", "| released |"))
        third = gen(tmp)
        check("hand-edits inside the block are overwritten", "| released |" not in third)
        check("only one block ever exists", third.count("STATUS:BEGIN") == 1)

    print()
    if failures:
        print(f"{len(failures)} failed:", *failures, sep="\n  ", file=sys.stderr)
        sys.exit(1)
    print("all status-block fixtures pass")


if __name__ == "__main__":
    main()
