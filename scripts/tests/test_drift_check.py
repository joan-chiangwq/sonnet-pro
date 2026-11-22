#!/usr/bin/env python3
"""Fixtures for drift-check.py and the pulse-timer installer.

Drift property: builder work reaches a feature branch as merge commits; a
ticket-scoped commit directly on the first-parent line is flagged, ordinary
planner/state commits are not, and a clean branch reports clean.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
DRIFT = os.path.join(SCRIPTS, "drift-check.py")
TIMER = os.path.join(SCRIPTS, "install-pulse-timer.sh")

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


def git(root, *args):
    subprocess.run(["git", "-C", root, "-c", "user.email=t@t",
                    "-c", "user.name=t"] + list(args),
                   check=True, capture_output=True, text=True)


def commit_file(root, rel, msg):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path) or root, exist_ok=True)
    with open(path, "a") as f:
        f.write("x\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)


def run_drift(root, *args):
    p = subprocess.run([sys.executable, DRIFT, *args], capture_output=True,
                       text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=root))
    return p.returncode, p.stdout + p.stderr


print("drift-check + pulse-timer fixtures\n")

with tempfile.TemporaryDirectory() as tmp:
    git(tmp, "init", "-q", "-b", "main")
    commit_file(tmp, "base.txt", "base")
    git(tmp, "switch", "-qc", "feature/02-accounts")
    # The sanctioned shape: builder work on a worktree branch, merged in.
    git(tmp, "switch", "-qc", "worktree-agent-abc")
    commit_file(tmp, "lib/auth.txt", "✨ feat(E2-T1): add the sign-in service")
    git(tmp, "switch", "-q", "feature/02-accounts")
    git(tmp, "merge", "--no-ff", "-q", "--no-edit", "worktree-agent-abc")
    # Legitimate first-parent traffic: state churn, docs — no ticket scope.
    commit_file(tmp, "planning/x.md", "🔧 chore(state): board churn")

    code, out = run_drift(tmp, "feature/02-accounts")
    check("merged builder work + state churn reads clean",
          code == 0 and "clean" in out, out)

    # The drift fingerprint: a ticket commit straight on the feature branch.
    commit_file(tmp, "lib/reset.txt", "✨ feat(E2-T2): add reset built in shared tree")
    code, out = run_drift(tmp, "feature/02-accounts")
    check("a ticket commit on first-parent is flagged", code == 1, out)
    check("the flag names the commit and ticket", "E2-T2" in out, out)
    check("and says it is a flag, not a wall", "not a wall" in out, out)

    code, out = run_drift(tmp)
    check("no-args mode sweeps all feature branches",
          code == 1 and "feature/02-accounts" in out, out)

    code, out = run_drift(tmp, "feature/nope")
    check("an unreadable branch is reported, not swallowed",
          code == 1 and "cannot read" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    git(tmp, "init", "-q", "-b", "main")
    commit_file(tmp, "base.txt", "base")
    code, out = run_drift(tmp)
    check("a repo with no feature branches reports nothing to check",
          code == 0, out)

    p = subprocess.run(["bash", TIMER, "--dry-run"], capture_output=True,
                       text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
    check("the timer installer dry-run emits a plist without installing",
          p.returncode == 0 and "StartInterval" in p.stdout
          and "pipeline-pulse.py" in p.stdout, p.stdout + p.stderr)
    check("dry-run touched nothing",
          not os.path.exists(os.path.expanduser(
              f"~/Library/LaunchAgents/com.harness.pulse.{os.path.basename(tmp)}.plist")))

    p = subprocess.run(["bash", TIMER, "not-a-number"], capture_output=True,
                       text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
    check("a malformed interval is refused", p.returncode == 1,
          p.stdout + p.stderr)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all drift-check + pulse-timer fixtures pass")
