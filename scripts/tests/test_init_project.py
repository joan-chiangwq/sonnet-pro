#!/usr/bin/env python3
"""Fixtures for scripts/init-project.py — the scaffold on-ramp's preflight.

Property: it hands off only when the kit is wired (setup-check clean) AND a real
master docs/PRD.md is present, and otherwise refuses with the specific reason —
essentials still blank, no master, a placeholder master, or a worktree checkout.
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


def build_repo(tmp, master="# Acme master PRD\n\nA real product.\n",
               claude_md="# CLAUDE.md\n\nReal project rules.\n"):
    """A ready-to-scaffold repo: essentials filled, real master PRD.

    Individual fixtures mutate one thing to prove the matching refusal.
    """
    for d in ("planning", "docs", "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    for name in ("init-project.py", "setup-check.py", "boards.py"):
        shutil.copy(os.path.join(REPO, "scripts", name),
                    os.path.join(tmp, "scripts", name))
    # The three ESSENTIAL_FILES, filled (no placeholders, no STACK markers).
    with open(os.path.join(tmp, "planning", "HARNESS.md"), "w") as f:
        f.write("# Harness\n\nStack and sensors, filled in.\n")
    with open(os.path.join(tmp, "scripts", "sensors.sh"), "w") as f:
        f.write("#!/usr/bin/env bash\necho green\n")
    with open(os.path.join(tmp, "CLAUDE.md"), "w") as f:
        f.write(claude_md)
    if master is not None:
        with open(os.path.join(tmp, "docs", "PRD.md"), "w") as f:
            f.write(master)


def run(tmp, root=None):
    p = subprocess.run(
        [sys.executable, os.path.join(tmp, "scripts", "init-project.py")],
        capture_output=True, text=True, cwd=tmp,
        env=dict(os.environ, CLAUDE_PROJECT_DIR=root or tmp))
    return p.returncode, p.stdout + p.stderr


print("init-project fixtures\n")

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = run(tmp)
    check("a wired repo with a real master PRD is ready", code == 0, out)
    check("it prints the scaffold sequence (draft-feature-prd)",
          "draft-feature-prd.py" in out, out)
    check("it points at PATHWAYS.md", "PATHWAYS.md" in out, out)
    check("it dispatches nothing itself",
          "hand this to the orchestrator" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, master=None)
    code, out = run(tmp)
    check("a missing master docs/PRD.md is refused", code != 0, out)
    check("the refusal names docs/PRD.md", "docs/PRD.md" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, master="# [APP_NAME]\n\n[one-line app description]\n")
    code, out = run(tmp)
    check("a placeholder master PRD is refused", code != 0, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, claude_md="# CLAUDE.md\n\nYou are the PM for [your app].\n")
    code, out = run(tmp)
    check("an essential blank (CLAUDE.md placeholder) is refused", code != 0,
          out)
    check("the refusal names the blank file", "CLAUDE.md" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    wt = os.path.join(tmp, ".claude", "worktrees", "wt")
    os.makedirs(wt, exist_ok=True)
    code, out = run(tmp, root=wt)
    check("a worktree checkout is refused", code != 0, out)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all init-project fixtures pass")
