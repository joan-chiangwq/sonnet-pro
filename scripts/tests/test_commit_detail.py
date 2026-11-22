#!/usr/bin/env python3
"""Fixtures for guard_commit_detail.py — a builder's commit records its work.

The observed failure: ticket commits whose messages were too short to tell
what changed or which files were touched. Property: a ticket-scoped commit is
refused unless its subject describes the change and its body names every
staged file with a real descriptor. Non-ticket commits and merges are not
this hook's business, and a broken environment fails open.
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(os.path.dirname(HERE), "hooks", "guard_commit_detail.py")

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True)


def repo_with_staged(tmp, files):
    git(tmp, "init", "-q", "-b", "main")
    git(tmp, "config", "user.email", "t@t")
    git(tmp, "config", "user.name", "t")
    with open(os.path.join(tmp, "base.txt"), "w") as f:
        f.write("base\n")
    git(tmp, "add", "-A")
    git(tmp, "commit", "-qm", "base")
    for rel in files:
        full = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(full) or tmp, exist_ok=True)
        with open(full, "w") as f:
            f.write("work\n")
    git(tmp, "add", "-A")


def run(command, cwd):
    payload = {"tool_input": {"command": command}, "cwd": cwd}
    p = subprocess.run([sys.executable, GUARD], input=json.dumps(payload),
                       capture_output=True, text=True,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=cwd))
    return p.returncode, p.stdout + p.stderr


print("commit-detail fixtures\n")

GOOD = ('git commit -m "✨ feat(E2-T3): add the local cache read path\n'
        '\n'
        '- lib/cache.txt — reads records from the on-device store before sync\n'
        '- lib/index.txt — keeps the lookup index the cache depends on"')

with tempfile.TemporaryDirectory() as tmp:
    repo_with_staged(tmp, ["lib/cache.txt", "lib/index.txt"])

    code, out = run(GOOD, tmp)
    check("a fully-described ticket commit is allowed", code == 0, out)

    code, out = run('git commit -m "fix(E2-T3): fix"', tmp)
    check("the observed shape — a too-short subject — is refused",
          code == 2, out)
    check("the refusal explains what a reader needs",
          "under-records" in out, out)

    code, out = run('git commit -m "✨ feat(E2-T3): add the local cache read path"',
                    tmp)
    check("a described subject with no per-file body is refused", code == 2, out)
    check("it names the undescribed files", "cache.txt" in out, out)

    code, out = run('git commit -m "✨ feat(E2-T3): add the local cache read path\n'
                    '\n- lib/cache.txt — reads records before sync\n'
                    '- lib/index.txt — index"', tmp)
    check("a thin per-file descriptor is refused", code == 2, out)

    code, out = run('git commit -m "🔧 chore(state): board churn from a transition"',
                    tmp)
    check("a non-ticket commit is not this hook's business", code == 0, out)

    msgfile = os.path.join(tmp, "msg.txt")
    with open(msgfile, "w") as f:
        f.write("✨ feat(E2-T3): short\n")
    code, out = run(f'git commit -F {msgfile}', tmp)
    check("a -F message is resolved and judged the same", code == 2, out)

with tempfile.TemporaryDirectory() as tmp:
    repo_with_staged(tmp, ["a.txt"])
    git(tmp, "commit", "-qm", "work")
    git(tmp, "switch", "-qc", "other")
    with open(os.path.join(tmp, "b.txt"), "w") as f:
        f.write("b\n")
    git(tmp, "add", "-A")
    git(tmp, "commit", "-qm", "other work")
    git(tmp, "switch", "-q", "main")
    git(tmp, "merge", "--no-commit", "--no-ff", "other")
    code, out = run('git commit -m "merge(E9-T1): m"', tmp)
    check("a merge in progress is exempt", code == 0, out)

p = subprocess.run([sys.executable, GUARD], input="garbage",
                   capture_output=True, text=True)
check("a broken payload fails open", p.returncode == 0, p.stdout + p.stderr)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all commit-detail fixtures pass")
