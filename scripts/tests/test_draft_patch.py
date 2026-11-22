#!/usr/bin/env python3
"""Fixtures for scripts/draft-patch.py — the patch lane as one command.

Property: one invocation produces a lintable patch-lane micro-epic — entry
states, `contract-changes: none`, T0 + the fix ticket with declared files,
and the one-paragraph plan — and refuses bad input loudly.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


def build_repo(tmp):
    for d in ("planning/boards", "planning/prds", "planning/.state", "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    for name in ("draft-epic.py", "draft-patch.py", "boards.py", "status.py",
                 "advance-status.py", "plog.sh", "lint-plan.py",
                 "dependents.py"):
        src = os.path.join(REPO, "scripts", name)
        if os.path.isfile(src):
            shutil.copy(src, os.path.join(tmp, "scripts", name))
    with open(os.path.join(tmp, "planning", "prds", "02-accounts.md"), "w") as f:
        f.write("# Accounts PRD\n")
    with open(os.path.join(tmp, "planning", "BOARD.md"), "w") as f:
        f.write("# BOARD\n\n<!-- STATUS:BEGIN -->\n<!-- STATUS:END -->\n")
    subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
    subprocess.run(["git", "-C", tmp, "-c", "user.email=t@t", "-c",
                    "user.name=t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", tmp, "-c", "user.email=t@t", "-c",
                    "user.name=t", "commit", "-qm", "base"], check=True)


def run(tmp, *args):
    p = subprocess.run(
        [sys.executable, os.path.join(tmp, "scripts", "draft-patch.py"), *args],
        capture_output=True, text=True, cwd=tmp,
        env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
    return p.returncode, p.stdout + p.stderr


print("draft-patch fixtures\n")

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = run(tmp, "02-accounts", "E12", "fix reset-link copy",
                    "The reset email screen shows the wrong helper text.",
                    "--files", "lib/ui/reset_screen.txt")
    check("a patch micro-epic is created in one act", code == 0, out)
    board = open(os.path.join(tmp, "planning", "boards",
                              "02-accounts.md")).read()
    check("it declares contract-changes: none",
          "<!-- contract-changes: none -->" in board, board[:400])
    check("T0 and the fix ticket exist at entry states",
          "E12-T0" in board and "E12-T1" in board
          and board.count("status: planned") >= 2, board[:400])
    check("the fix ticket declares its files",
          "files: [lib/ui/reset_screen.txt]" in board, board[:600])
    check("the one-paragraph plan is present",
          "## Build plan — E12" in board and "Patch lane" in board, "")
    check("next steps name the light path", "--light" in out, out)
    check("one contract-changes declaration, not two",
          board.count("<!-- contract-changes:") == 1, board[:600])
    check("tickets carry no legacy agent/model routing",
          "agent:" not in board and "model:" not in board, board[:600])
    goal = [l for l in board.splitlines() if l.startswith("Goal:")]
    check("the Goal is the whole title, not a cut-off paragraph",
          goal and "fix reset-link copy" in goal[0], goal)
    head = board[board.index("### E12"):]
    check("the header block stays together above the tickets",
          head.index("Tests:") < head.index("E12-T0")
          and head.index("Build plan:") < head.index("E12-T0"), head[:600])

    lint = subprocess.run(
        [sys.executable, os.path.join(tmp, "scripts", "lint-plan.py"), "E12"],
        capture_output=True, text=True, cwd=tmp,
        env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
    check("the result lints clean", lint.returncode == 0,
          lint.stdout + lint.stderr)

    code, out = run(tmp, "02-accounts", "NOTANEPIC", "t", "w")
    check("a malformed epic id is refused", code == 1, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = run(tmp, "09-missing", "E12", "t", "w")
    check("a missing PRD is refused (draft-epic's guarantee holds)",
          code == 1, out)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all draft-patch fixtures pass")
