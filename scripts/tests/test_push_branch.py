#!/usr/bin/env python3
"""push-branch.sh: the end-of-branch backup push, records first.

Pins: a feature branch is pushed and never merged into main; uncommitted
records refuse the push; an unknown branch name is refused; nothing that is
not main or feature/* leaves the machine. Uses a local bare repo as `origin`,
so nothing here touches the network.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
failures = 0


def check(name, ok, detail=""):
    global failures
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures += 1
        print(f"        {detail[:300]}")


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def repo(tmp):
    remote = os.path.join(tmp, "remote.git")
    work = os.path.join(tmp, "work")
    git("init", "-q", "--bare", remote, cwd=tmp)
    os.makedirs(os.path.join(work, "scripts"))
    shutil.copy(os.path.join(SCRIPTS, "push-branch.sh"), os.path.join(work, "scripts"))
    shutil.copy(os.path.join(SCRIPTS, "plog.sh"), os.path.join(work, "scripts"))
    git("init", "-q", "-b", "main", cwd=work)
    git("config", "user.email", "t@example.com", cwd=work)
    git("config", "user.name", "T", cwd=work)
    with open(os.path.join(work, ".gitignore"), "w") as f:
        f.write("planning/.state/\n")
    git("add", "-A", cwd=work)
    git("commit", "-qm", "base", cwd=work)
    git("remote", "add", "origin", remote, cwd=work)
    git("checkout", "-q", "-b", "feature/09-fixture", cwd=work)
    with open(os.path.join(work, "prd.md"), "w") as f:
        f.write("draft\n")
    git("add", "-A", cwd=work)
    git("commit", "-qm", "draft", cwd=work)
    return work, remote


def push(work, *args):
    p = subprocess.run(["bash", "scripts/push-branch.sh", *args], cwd=work,
                       capture_output=True, text=True,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=work))
    return p.returncode, p.stdout + p.stderr


print("push-branch fixtures\n")
with tempfile.TemporaryDirectory() as tmp:
    work, remote = repo(tmp)
    with open(os.path.join(work, "prd.md"), "a") as f:
        f.write("unsaved\n")
    code, out = push(work)
    check("uncommitted records refuse the push", code == 1 and "commit the records" in out, out)
    git("checkout", "--", "prd.md", cwd=work)

    code, out = push(work)
    heads = git("ls-remote", "--heads", remote, cwd=tmp).stdout
    check("a feature branch is pushed", code == 0 and "feature/09-fixture" in heads, out + heads)
    check("and main is not touched by it", "refs/heads/main" not in heads, heads)

    code, out = push(work, "feature/nope")
    check("an unknown branch is refused", code == 1 and "no local branch" in out, out)

    git("checkout", "-q", "-b", "scratch", cwd=work)
    code, out = push(work)
    check("a branch that is not main or feature/* is refused", code == 1, out)

if failures:
    sys.exit(f"{failures} push-branch fixture(s) failed")
print("all push-branch fixtures pass")
