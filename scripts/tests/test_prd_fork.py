#!/usr/bin/env python3
"""The dispatch gate refuses to plan against a PRD that forked.

Once the 03-core-flows PRD existed in two versions. The Gate-1-approved
revision sat on one branch and was never an ancestor of the branch the work
happened on; the copy there descended from a pre-bounce draft that had silently
lost two decisions the owner had personally made. Boards, a build plan and 42
acceptance cases were built on it, and both Gate-2 rounds reviewed the wrong
premise. Nothing in the harness checked. Roughly three hours went into finding
and repairing it.

So Gate-1 approval now fingerprints the PRD's *content*, and the planner
dispatch gate refuses when that content appears nowhere in the working branch's
history. These fixtures pin the four behaviours that matter:

  - a PRD edited after approval still dispatches (documents are meant to evolve)
  - a PRD whose approved text never reached this branch is denied
  - an approval with no recorded fingerprint dispatches (backward compatible)
  - a rebase, which rewrites every commit id, is NOT read as a fork

Run: python3 scripts/tests/test_prd_fork.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HOOK = os.path.join(REPO, "scripts", "hooks", "gate_dispatch.py")

BOARD = """# Board — Fixture

### E9 — Fixture epic   [source: planning/prds/fixture.md]
Goal: a fixture   Status: draft

- [ ] E9-T0 wire the cases — agent: backend — model: sonnet — deps: [] — status: planned
"""

PROMPT = "EPIC: E9\nplan this"


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def build_tree(tmp, prd_text):
    """A minimal repo the hook can resolve: a board, a PRD, a gate ledger."""
    os.makedirs(os.path.join(tmp, "planning", "boards"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "planning", "prds"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "planning", ".state"), exist_ok=True)
    with open(os.path.join(tmp, "planning", "boards", "fixture.md"), "w") as f:
        f.write(BOARD)
    with open(os.path.join(tmp, "planning", "prds", "fixture.md"), "w") as f:
        f.write(prd_text)
    git("init", "-q", cwd=tmp)
    git("config", "user.email", "t@example.com", cwd=tmp)
    git("config", "user.name", "T", cwd=tmp)
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "fixture", cwd=tmp)


def write_gates(tmp, blob):
    rec = {"fixture": {"confirmed": "2026-01-01T00:00:00Z", "gate1": "approved"}}
    if blob:
        rec["fixture"]["gate1_prd_blob"] = blob
    with open(os.path.join(tmp, "planning", ".state", "gates.json"), "w") as f:
        json.dump(rec, f)


def blob_of(tmp, rel):
    return git("hash-object", rel, cwd=tmp).stdout.strip()


def dispatch(tmp):
    """Run the hook exactly as the harness does. Returns (exit_code, stderr)."""
    payload = json.dumps({
        "tool_name": "Agent",
        "tool_input": {"subagent_type": "engineer", "prompt": PROMPT},
    })
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    p = subprocess.run([sys.executable, HOOK], input=payload, capture_output=True,
                       text=True, env=env, cwd=tmp)
    return p.returncode, p.stderr


results = []


def check(name, condition, detail=""):
    results.append((name, condition, detail))
    print(f"  {'PASS' if condition else 'FAIL'}  {name}")
    if not condition and detail:
        print(f"        {detail}")


print("PRD-fork fixtures\n")

# 1. Approved text unchanged — dispatch allowed.
with tempfile.TemporaryDirectory() as tmp:
    build_tree(tmp, "# Fixture PRD\n\nDecision 1: the approved decision.\n")
    write_gates(tmp, blob_of(tmp, "planning/prds/fixture.md"))
    code, err = dispatch(tmp)
    check("the approved text, untouched, dispatches", code == 0, err.strip()[:200])

# 2. Approved then legitimately edited — still allowed (documents evolve).
with tempfile.TemporaryDirectory() as tmp:
    build_tree(tmp, "# Fixture PRD\n\nDecision 1: the approved decision.\n")
    approved = blob_of(tmp, "planning/prds/fixture.md")
    write_gates(tmp, approved)
    with open(os.path.join(tmp, "planning", "prds", "fixture.md"), "a") as f:
        f.write("\nDecision 2: added after approval, on top of it.\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "evolve the PRD", cwd=tmp)
    code, err = dispatch(tmp)
    check("a PRD edited after approval still dispatches", code == 0, err.strip()[:200])

# 3. The real failure: the approved text never reached this branch.
with tempfile.TemporaryDirectory() as tmp:
    build_tree(tmp, "# Fixture PRD\n\nDecision 1: the STALE draft.\n")
    # Fingerprint of text that exists only elsewhere — never committed here.
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as other:
        other.write("# Fixture PRD\n\nDecision 1: the APPROVED text.\n"
                    "Decision 17: an owner decision only this copy carries.\n")
        other_path = other.name
    foreign = git("hash-object", other_path, cwd=tmp).stdout.strip()
    os.unlink(other_path)
    write_gates(tmp, foreign)
    code, err = dispatch(tmp)
    check("a forked PRD is denied", code == 2, f"exit {code}: {err.strip()[:200]}")
    check("the denial says the PRD forked and names the remedy",
          "forked" in err and "product-manager" in err, err.strip()[:200])

# 4. Backward compatible: approvals recorded before fingerprints existed.
with tempfile.TemporaryDirectory() as tmp:
    build_tree(tmp, "# Fixture PRD\n\nDecision 1: whatever.\n")
    write_gates(tmp, None)
    code, err = dispatch(tmp)
    check("an approval with no fingerprint dispatches", code == 0, err.strip()[:200])

# 5. A rebase rewrites every commit id. It must not read as a fork.
with tempfile.TemporaryDirectory() as tmp:
    build_tree(tmp, "# Fixture PRD\n\nDecision 1: the approved decision.\n")
    approved = blob_of(tmp, "planning/prds/fixture.md")
    write_gates(tmp, approved)
    with open(os.path.join(tmp, "planning", "prds", "fixture.md"), "a") as f:
        f.write("\nDecision 2: later work.\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "later work", cwd=tmp)
    # Rewrite history wholesale — every commit id changes, content does not.
    git("rebase", "--root", "--committer-date-is-author-date", cwd=tmp)
    code, err = dispatch(tmp)
    check("a rebased branch is not mistaken for a fork", code == 0, err.strip()[:200])

failed = [n for n, ok, _ in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} PRD-fork fixtures pass")
