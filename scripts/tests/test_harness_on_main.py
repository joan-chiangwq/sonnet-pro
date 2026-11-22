#!/usr/bin/env python3
"""guard_commit_scope.py — a harness commit must land on main.

The failure this pins: once the orchestrator agent, the model
pinning, and the roster-table watcher all landed as `chore(harness)` commits
directly on feature/02-accounts and sat there — unmerged, invisible to
any other feature branch — until the owner asked whether they'd reached main.
CLAUDE.md already said "the harness changes on main only"; the branch-scope
rule in this same hook explicitly waved unscoped commits through ("harness,
docs and owner commits are outside the pipeline"), so nothing ever checked it.

Run: python3 scripts/tests/test_harness_on_main.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HOOK = os.path.join(REPO, "scripts", "hooks", "guard_commit_scope.py")


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def build_repo(tmp, branch="feature/09-fixture", staged=()):
    git("init", "-q", cwd=tmp)
    git("config", "user.email", "t@example.com", cwd=tmp)
    git("config", "user.name", "T", cwd=tmp)
    os.makedirs(os.path.join(tmp, "planning", "boards"), exist_ok=True)
    with open(os.path.join(tmp, "planning", "boards", "09-fixture.md"), "w") as f:
        f.write("### E9 — Fixture\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base", cwd=tmp)
    if branch != "main":
        git("checkout", "-q", "-b", branch, cwd=tmp)

    for path in staged:
        full = os.path.join(tmp, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write("// fixture\n")
        git("add", "--", path, cwd=tmp)


def run_hook(tmp, command):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    p = subprocess.run(
        [sys.executable, HOOK], input=json.dumps(payload),
        capture_output=True, text=True, env=env, cwd=tmp, timeout=30,
    )
    return p.returncode, p.stdout + p.stderr


results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:400]}")


print("harness-on-main fixtures\n")

# 1. THE case: today's actual drift, replayed.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[".claude/agents/orchestrator.md"])
    code, out = run_hook(tmp, 'git commit -m "🔧 chore(harness): add orchestrator"')
    check("a harness commit on a feature branch is refused", code == 2, out)
    check("it names the touched file", "orchestrator.md" in out, out)
    check("it gives the two-command fix", "git switch main" in out, out)

# 2. The same commit on main is exactly the sanctioned path.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, branch="main", staged=["WORKFLOW.md"])
    code, out = run_hook(tmp, 'git commit -m "🔧 chore(harness): update roster"')
    check("the identical commit on main is allowed", code == 0, out)

# 3. A feature branch receiving main's harness work via merge must not trip
#    this — that is the rule's own sanctioned path, not a violation of it.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[])
    os.makedirs(os.path.join(tmp, ".git"), exist_ok=True)
    with open(os.path.join(tmp, ".git", "MERGE_HEAD"), "w") as f:
        f.write("deadbeef\n")
    full = os.path.join(tmp, "CLAUDE.md")
    with open(full, "w") as f:
        f.write("merged content\n")
    git("add", "--", "CLAUDE.md", cwd=tmp)
    code, out = run_hook(tmp, 'git commit -m "🔀 merge: bring main harness in"')
    check("a merge in progress is exempt regardless of branch", code == 0, out)

# 4. Every named prefix is covered, not just the agent files.
for path in (
    "WORKFLOW.md", "CLAUDE.md", "scripts/hooks/guard_commit_scope.py",
    "planning/HARNESS.md",
):
    with tempfile.TemporaryDirectory() as tmp:
        build_repo(tmp, staged=[path])
        code, out = run_hook(tmp, 'git commit -m "🔧 chore(harness): edit it"')
        check(f"{path} is treated as harness", code == 2, out)

# 5. A commit that never touches a harness path is unaffected, on any branch.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=["lib/ui/sheets/edit_task_sheet.dart"])
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): the edit sheet"')
    check("ordinary app code on a feature branch is unaffected", code == 0, out)

# 6. A mixed commit (app code plus a harness file) still trips it — the
#    E2b-T2 lesson from the acceptance-ruling guard applies here too: hiding
#    the harness edit among real work must not slip through.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=["lib/ui/sheets/edit_task_sheet.dart", "CLAUDE.md"])
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): the edit sheet"')
    check("a harness file buried in a feature commit is still refused",
          code == 2, out)

# 7. A guard with a bug must never wedge all committing.
with tempfile.TemporaryDirectory() as tmp:
    code, out = run_hook(tmp, 'git commit -m "🔧 chore(harness): in a non-repo"')
    check("a broken environment fails open rather than blocking", code == 0, out)

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} harness-on-main fixtures pass")
