#!/usr/bin/env python3
"""Fixtures for per-stage build branches (owner ruling 2026-10-24).

Run: python3 scripts/tests/test_stage_branches.py

The owner's rule: plan on `feature/<prd-key>`, build each epic on its own
`feature/<prd-key>-<epic>`, push that branch, then merge it into main and push
main. These fixtures pin the three moving parts in a throwaway repo:

  - start-stage.sh cuts the stage branch from the planning branch, with main
    merged in first, and resumes cleanly when the branch already exists;
  - guard_commit_scope.py holds an epic's commits to its stage branch once it
    exists (and to the planning branch before that);
  - release-epic.sh (no remote) merges the STAGE branch into main and brings
    the planning branch back up to date.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
REPO = os.path.dirname(SCRIPTS)

BOARD = """# Board — 09 Fixture

### E9a — Fixture stage   [source: planning/prds/09-fixture.md]
Goal: a fixture   Status: qa

- [ ] E9a-T0 land it — deps: [] — status: built
"""

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[-500:]}")


def git(root, *args, ok=True):
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if ok and p.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {p.stderr}")
    return p.stdout.strip()


def make_repo(tmp):
    root = os.path.join(tmp, "repo")
    os.makedirs(os.path.join(root, "planning", "boards"))
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    shutil.copytree(SCRIPTS, os.path.join(root, "scripts"),
                    ignore=shutil.ignore_patterns("tests", "__pycache__"))
    with open(os.path.join(root, ".gitignore"), "w") as f:
        f.write("planning/.state/pipeline.log\n__pycache__/\n")
    with open(os.path.join(root, "README.md"), "w") as f:
        f.write("fixture\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    git(root, "switch", "-qc", "feature/09-fixture")
    with open(os.path.join(root, "planning", "boards", "09-fixture.md"), "w") as f:
        f.write(BOARD)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "board")
    # main moves on after the feature branched, so start-stage must merge it in.
    git(root, "switch", "-q", "main")
    with open(os.path.join(root, "MAIN_ONLY.md"), "w") as f:
        f.write("released elsewhere\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "main moves")
    return root


def run(root, *cmd):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    return subprocess.run(list(cmd), cwd=root, capture_output=True, text=True, env=env)


def guard(root, message):
    payload = {"tool_name": "Bash", "cwd": root,
               "tool_input": {"command": f"git commit -m '{message}'"}}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    p = subprocess.run([sys.executable, os.path.join(root, "scripts", "hooks",
                                                     "guard_commit_scope.py")],
                       input=json.dumps(payload), cwd=root, capture_output=True,
                       text=True, env=env)
    return p.returncode, p.stderr


def main():
    print("stage-branch fixtures\n")
    with tempfile.TemporaryDirectory() as tmp:
        root = make_repo(tmp)

        # Before the stage branch exists, epic commits belong on the planning branch.
        git(root, "switch", "-q", "feature/09-fixture")
        code, _ = guard(root, "✨ feat(E9a-T0): plan")
        check("before a stage branch, the planning branch is the right place", code == 0)

        p = run(root, "bash", "scripts/start-stage.sh", "09-fixture", "E9a")
        here = git(root, "rev-parse", "--abbrev-ref", "HEAD")
        check("start-stage cuts feature/<prd>-<epic>", p.returncode == 0
              and here == "feature/09-fixture-E9a", p.stdout + p.stderr)
        check("the stage starts with main merged in",
              os.path.exists(os.path.join(root, "MAIN_ONLY.md")))

        p = run(root, "bash", "scripts/start-stage.sh", "09-fixture", "E9a")
        check("re-running start-stage resumes on the stage branch",
              p.returncode == 0 and "resume" in p.stdout, p.stdout + p.stderr)

        code, _ = guard(root, "✨ feat(E9a-T0): build")
        check("on the stage branch, the epic's commit is allowed", code == 0)
        git(root, "switch", "-q", "feature/09-fixture")
        code, err = guard(root, "✨ feat(E9a-T0): build")
        check("once a stage branch exists, the planning branch is refused",
              code == 2 and "feature/09-fixture-E9a" in err, err)

        p = run(root, "bash", "scripts/start-stage.sh", "09-fixture", "bad")
        check("a malformed epic id is refused", p.returncode == 1)

        # Release (no remote): the stage branch, not the planning branch, merges.
        git(root, "switch", "-q", "feature/09-fixture-E9a")
        with open(os.path.join(root, "STAGE_WORK.md"), "w") as f:
            f.write("built on the stage\n")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "stage work")
        board = os.path.join(root, "planning", "boards", "09-fixture.md")
        with open(board) as f:
            text = f.read()
        with open(board, "w") as f:
            f.write(text.replace("Status: qa", "Status: released"))
        git(root, "add", "-A")
        git(root, "commit", "-qm", "released")
        p = run(root, "bash", "scripts/release-epic.sh", "E9a")
        check("release names the stage branch", "feature/09-fixture-E9a" in p.stdout,
              p.stdout + p.stderr)
        merged = subprocess.run(["git", "merge-base", "--is-ancestor",
                                 "feature/09-fixture-E9a", "main"], cwd=root).returncode
        check("release merges the stage branch into main", p.returncode == 0 and merged == 0,
              p.stdout + p.stderr)
        synced = subprocess.run(["git", "merge-base", "--is-ancestor", "main",
                                 "feature/09-fixture"], cwd=root).returncode
        check("release brings the planning branch up to date with main", synced == 0,
              p.stdout + p.stderr)

    print("\nall stage-branch fixtures pass" if all(results)
          else f"\n{results.count(False)} stage-branch fixture(s) FAILED")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
