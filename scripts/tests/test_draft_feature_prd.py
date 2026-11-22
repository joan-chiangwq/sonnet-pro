#!/usr/bin/env python3
"""Fixtures for scripts/draft-feature-prd.py — the scaffold's PRD stubber.

Property: one invocation creates a numbered feature-PRD stub in the right place,
staged, from a title and a goal — and refuses bad input loudly (malformed key,
no master to refine, an existing PRD, a worktree checkout).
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


def build_repo(tmp, with_master=True):
    for d in ("planning/prds", "docs", "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    for name in ("draft-feature-prd.py", "boards.py"):
        shutil.copy(os.path.join(REPO, "scripts", name),
                    os.path.join(tmp, "scripts", name))
    if with_master:
        with open(os.path.join(tmp, "docs", "PRD.md"), "w") as f:
            f.write("# Acme master PRD\n\nA real product.\n")
    subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
    subprocess.run(["git", "-C", tmp, "-c", "user.email=t@t", "-c",
                    "user.name=t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", tmp, "-c", "user.email=t@t", "-c",
                    "user.name=t", "commit", "-qm", "base"], check=True)


def run(tmp, *args, root=None):
    p = subprocess.run(
        [sys.executable, os.path.join(tmp, "scripts", "draft-feature-prd.py"),
         *args],
        capture_output=True, text=True, cwd=tmp,
        env=dict(os.environ, CLAUDE_PROJECT_DIR=root or tmp))
    return p.returncode, p.stdout + p.stderr


print("draft-feature-prd fixtures\n")

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = run(tmp, "01-foundation", "Foundation",
                    "stand up the stack and the first slice")
    check("a feature PRD stub is created in one act", code == 0, out)
    prd_path = os.path.join(tmp, "planning", "prds", "01-foundation.md")
    check("it lands at planning/prds/<nn>-<slug>.md", os.path.isfile(prd_path),
          out)
    prd = open(prd_path).read() if os.path.isfile(prd_path) else ""
    check("it carries the title and goal",
          "Foundation" in prd and "stand up the stack" in prd, prd[:400])
    check("it points at the master PRD", "docs/PRD.md" in prd, prd[:400])
    staged = subprocess.run(
        ["git", "-C", tmp, "diff", "--cached", "--name-only"],
        capture_output=True, text=True).stdout
    check("the stub is git-added", "planning/prds/01-foundation.md" in staged,
          staged)
    check("next steps name start-feature", "start-feature.sh" in out, out)

    code, out = run(tmp, "01-foundation", "Dup", "again")
    check("an existing PRD is refused", code != 0, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = run(tmp, "NOTAKEY", "T", "g")
    check("a malformed key is refused", code != 0, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, with_master=False)
    code, out = run(tmp, "01-foundation", "T", "g")
    check("a missing master docs/PRD.md is refused", code != 0, out)
    check("the refusal points at init-project", "init-project" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    wt = os.path.join(tmp, ".claude", "worktrees", "wt")
    os.makedirs(wt, exist_ok=True)
    build_repo(wt)
    code, out = run(tmp, "01-foundation", "T", "g", root=wt)
    check("a worktree checkout is allowed (parallel features, owner 2026-10-29)",
          code == 0 and os.path.isfile(os.path.join(wt, "planning/prds/01-foundation.md")), out)
    check("it names the WORKTREE line the dispatches need", f"WORKTREE: {wt}" in out, out)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all draft-feature-prd fixtures pass")
