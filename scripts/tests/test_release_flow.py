#!/usr/bin/env python3
"""Fixtures for the release-flow harness: guard_push.py, release-epic.sh,
start-feature.sh.

The property under test is ordering: records land with or before the code,
and the push is always the LAST act. The observed real failure — code pushed
to main first, the work-progress records committed after — must be refused in
every shape it can take.
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
GUARD = os.path.join(SCRIPTS, "hooks", "guard_push.py")
RELEASE = os.path.join(SCRIPTS, "release-epic.sh")
START = os.path.join(SCRIPTS, "start-feature.sh")

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                          text=True)


def make_repo(tmp):
    """A repo with main, a feature branch carrying a released epic's board,
    and the pipeline scripts the shell scripts expect to find."""
    git(tmp, "init", "-q", "-b", "main")
    git(tmp, "config", "user.email", "t@t")
    git(tmp, "config", "user.name", "t")
    os.makedirs(os.path.join(tmp, "planning", "boards"))
    os.makedirs(os.path.join(tmp, "scripts"))
    # plog.sh stub so the scripts' logging calls succeed quietly
    with open(os.path.join(tmp, "scripts", "plog.sh"), "w") as f:
        f.write("#!/usr/bin/env bash\nexit 0\n")
    with open(os.path.join(tmp, "README.md"), "w") as f:
        f.write("base\n")
    git(tmp, "add", "-A")
    git(tmp, "commit", "-qm", "base")
    git(tmp, "switch", "-qc", "feature/09-widgets")
    board = os.path.join(tmp, "planning", "boards", "09-widgets.md")
    with open(board, "w") as f:
        f.write("### E9 — Widgets   [source: planning/prds/09-widgets.md]\n"
                "Goal: widgets   Status: released\n")
    with open(os.path.join(tmp, "code.txt"), "w") as f:
        f.write("the feature\n")
    git(tmp, "add", "-A")
    git(tmp, "commit", "-qm", "feature work + records")
    return board


def run_guard(command, cwd):
    payload = {"tool_input": {"command": command}, "cwd": cwd}
    p = subprocess.run([sys.executable, GUARD], input=json.dumps(payload),
                       capture_output=True, text=True,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=cwd))
    return p.returncode, p.stdout + p.stderr


def sh(script, cwd, *args):
    p = subprocess.run(["bash", script, *args], cwd=cwd, capture_output=True,
                       text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=cwd))
    return p.returncode, p.stdout + p.stderr


print("release-flow fixtures\n")

# --- guard_push.py -----------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    make_repo(tmp)

    code, out = run_guard("ls -la", tmp)
    check("a non-push command passes untouched", code == 0, out)

    code, out = run_guard("git push origin main", tmp)
    check("an ad-hoc push of main is refused", code == 2, out)
    check("and the refusal names the release script",
          "release-epic.sh" in out, out)

    code, out = run_guard("git push --force origin feature/09-widgets", tmp)
    check("a force-push is refused outright", code == 2, out)

    code, out = run_guard("git push origin feature/09-widgets", tmp)
    check("a feature push with committed records is allowed", code == 0, out)

    # The observed failure shape: records changed but not committed, push anyway.
    with open(os.path.join(tmp, "planning", "boards", "09-widgets.md"),
              "a") as f:
        f.write("\nRelease note: shipped.\n")
    code, out = run_guard("git push origin feature/09-widgets", tmp)
    check("a push with uncommitted records is refused (the observed shape)",
          code == 2, out)
    check("and it says records come before the push",
          "before" in out.lower(), out)

    p = subprocess.run([sys.executable, GUARD], input="not json at all",
                       capture_output=True, text=True)
    check("a broken payload fails open", p.returncode == 0,
          p.stdout + p.stderr)

# --- release-epic.sh ---------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    board = make_repo(tmp)

    code, out = sh(RELEASE, tmp, "E9", "--no-push")
    ok_merge = git(tmp, "merge-base", "--is-ancestor",
                   "feature/09-widgets", "main").returncode == 0
    check("release merges the released feature into main", code == 0
          and ok_merge, out)
    check("the push is reported as the final, separate act",
          "push" in out.lower(), out)

    code, out = sh(RELEASE, tmp, "E9", "--no-push")
    check("re-running is a no-op resume, not a second merge", code == 0
          and "already merged" in out, out)

    with open(board, "a") as f:
        f.write("\nlate-arriving record\n")
    code, out = sh(RELEASE, tmp, "E9", "--no-push")
    check("uncommitted records stop the release before anything moves",
          code == 1 and "uncommitted" in out.lower(), out)

    code, out = sh(RELEASE, tmp, "E7")
    check("an epic on no board is refused", code == 1, out)

# --- start-feature.sh --------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    make_repo(tmp)
    git(tmp, "switch", "-q", "main")

    code, out = sh(START, tmp, "10-reports")
    head = git(tmp, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    check("a new feature branch is created off main",
          code == 0 and head == "feature/10-reports", out + head)

    git(tmp, "switch", "-q", "main")
    code, out = sh(START, tmp, "10-reports")
    head = git(tmp, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    check("an existing branch is resumed, not recreated",
          code == 0 and "already exists" in out
          and head == "feature/10-reports", out)

    code, out = sh(START, tmp, "BAD KEY!")
    check("a malformed key is refused", code == 1, out)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all release-flow fixtures pass")
