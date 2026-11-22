#!/usr/bin/env python3
"""Fixtures for parallel-feature dispatch: the 'WORKTREE:' line.

Run: python3 scripts/tests/test_dispatch_worktree.py

Owner ruling 2026-10-29: feature 03 is built in its own git worktree while 02
builds in the project root. The dispatch gate reads boards and ledgers, so it
must read the worktree's copy when told to — and only a worktree git has
registered, never a directory a prompt merely names.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(os.path.dirname(HERE), "hooks", "gate_dispatch.py")

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:400]}")


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def dispatch(root, prompt):
    payload = {"tool_name": "Agent", "tool_input": {
        "subagent_type": "adversarial-reviewer", "prompt": prompt}}
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True, cwd=root, timeout=60,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=root))
    return p.returncode, p.stdout + p.stderr


print("dispatch-worktree fixtures\n")
with tempfile.TemporaryDirectory() as tmp:
    root = os.path.join(tmp, "repo")
    os.makedirs(root)
    git(root, "init", "-q", "-b", "main")
    write(root, "planning/.state/gates.json", "{}")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    wt = os.path.join(tmp, "wt-03")
    git(root, "worktree", "add", "-q", "-b", "feature/03-x", wt)
    write(wt, "planning/.state/gates.json", json.dumps({"03-x": {"confirmed": "2026-10-29"}}))
    stray = os.path.join(tmp, "stray")
    write(stray, "planning/.state/gates.json", json.dumps({"03-x": {"confirmed": "2026-10-29"}}))

    code, out = dispatch(root, "GATE: 1\nPRD: 03-x\n")
    check("without WORKTREE the root's ledger is read (no confirmation → denied)",
          code != 0 and "no recorded user confirmation" in out, out)

    code, out = dispatch(root, f"GATE: 1\nPRD: 03-x\nWORKTREE: {wt}\n")
    check("WORKTREE naming a registered worktree reads its ledger (allowed)",
          code == 0 and '"allow"' in out, out)
    def log(where):
        path = os.path.join(where, "planning/.state/pipeline.log")
        return open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    check("the allowed dispatch is logged in the worktree, not the root",
          "|hook|dispatch|03-x|" in log(wt) and "|dispatch|03-x|" not in log(root),
          log(wt) + log(root))

    code, out = dispatch(root, f"GATE: 1\nPRD: 03-x\nWORKTREE: {stray}\n")
    check("WORKTREE naming an unregistered directory is denied",
          code != 0 and "not a registered git worktree" in out, out)

# File hooks follow the edited file into its worktree (boards.adopt_worktree).
PRD_HOOK = os.path.join(os.path.dirname(HERE), "hooks", "prd_consistency.py")
with tempfile.TemporaryDirectory() as tmp:
    root = os.path.join(tmp, "repo")
    wt = os.path.join(root, ".claude", "worktrees", "03-x")
    write(wt, "planning/prds/03-x.md", "# prd\n")
    write(wt, "CHANGELOG.md", "# Changelog\n")
    write(root, "CHANGELOG.md", "# Changelog\n")
    payload = {"tool_name": "Edit", "tool_input": {
        "file_path": os.path.join(wt, "planning/prds/03-x.md")}}
    subprocess.run([sys.executable, PRD_HOOK], input=json.dumps(payload),
                   capture_output=True, text=True, cwd=root, timeout=60,
                   env=dict(os.environ, CLAUDE_PROJECT_DIR=root))
    wt_log = os.path.join(wt, "planning/.state/pipeline.log")
    root_log = os.path.join(root, "planning/.state/pipeline.log")
    check("a PRD edit inside a worktree is logged in that worktree, not the root",
          os.path.exists(wt_log) and "prd-edit|03-x" in open(wt_log).read()
          and not os.path.exists(root_log))

# Commit/push guards follow a command's own `cd X &&` or `git -C X`.
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hooks"))
import cmdcwd  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:
    check("a leading cd names the directory git runs in",
          cmdcwd.command_dir(f"cd {tmp} && git commit -m x") == tmp)
    check("a quoted cd path is read whole",
          cmdcwd.command_dir(f'cd "{tmp}" && git add -A') == tmp)
    check("git -C names the directory",
          cmdcwd.command_dir(f"git -C {tmp} commit -m x") == tmp)
    check("no cd and no -C leaves the session folder in charge",
          cmdcwd.command_dir("git commit -m x") is None)
    check("a cd to a missing directory is ignored",
          cmdcwd.command_dir(f"cd {tmp}/nope && git commit") is None)

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} dispatch-worktree fixtures pass")
