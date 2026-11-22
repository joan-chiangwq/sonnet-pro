#!/usr/bin/env python3
"""scripts/merge-ticket.sh — merging and recording as one resumable act.

The failure these fixtures pin: once a planner died three times
between `git merge` and `advance-status.py`. Each time the code was merged and
safe while the board still read `building`, so the epic idled — once overnight —
until a heartbeat spotted the mismatch. The remedy is one command that can be
re-run: it must detect what already happened and continue, never repeat.

What matters here is the resume path and the refusals, not the happy path — a
merge helper that quietly re-merges, or that records a ticket whose tree is red,
would be worse than the hand-run steps it replaces.

Run: python3 scripts/tests/test_merge_ticket.py
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(REPO, "scripts", "merge-ticket.sh")

BOARD = """# Board — Fixture

### E9 — Fixture epic   [source: planning/prds/fixture.md]
Goal: a fixture   Status: building

- [ ] E9-T1 a fixture ticket — agent: backend — model: sonnet — deps: [] — status: {status}
"""

# A sensor that reports whatever the fixture wants, so the "red tree" case is
# testable without breaking anything real.
SENSORS_GREEN = "#!/usr/bin/env bash\necho 'SENSORS: GREEN'\nexit 0\n"
SENSORS_RED = "#!/usr/bin/env bash\necho 'SENSORS: RED'\nexit 1\n"


def git(*args, cwd, check=False):
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {p.stderr}")
    return p


def build_repo(tmp, ticket_status="building", sensors=SENSORS_GREEN):
    """A repo with a board, a feature branch and one finished ticket branch."""
    for d in ("planning/boards", "planning/.state", "scripts"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)

    # The worklog evidence the built-gate now demands (owner rule: work is
    # recorded as a filled template, not a one-liner).
    os.makedirs(os.path.join(tmp, "planning", "worklogs"), exist_ok=True)
    with open(os.path.join(tmp, "planning", "worklogs", "E9-T1.md"), "w") as f:
        f.write("# Work log — E9-T1\n\n## What changed\n"
                "- widget.txt — added the fixture widget content\n"
                "- helper.txt — added the helper the widget reads\n"
                "\n## Decisions made\nnone\n\n## How it was verified\n"
                "fixture sensors green\n")

    with open(os.path.join(tmp, "planning", "boards", "fixture.md"), "w") as f:
        f.write(BOARD.format(status=ticket_status))

    # The real scripts the helper calls through to.
    for name in ("advance-status.py", "boards.py", "status.py", "plog.sh"):
        src = os.path.join(REPO, "scripts", name)
        if os.path.isfile(src):
            with open(src) as a, open(os.path.join(tmp, "scripts", name), "w") as b:
                b.write(a.read())
    sh = os.path.join(tmp, "scripts", "sensors.sh")
    with open(sh, "w") as f:
        f.write(sensors)
    os.chmod(sh, 0o755)

    git("init", "-q", cwd=tmp, check=True)
    git("config", "user.email", "t@example.com", cwd=tmp)
    git("config", "user.name", "T", cwd=tmp)
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base", cwd=tmp, check=True)
    base = git("rev-parse", "--abbrev-ref", "HEAD", cwd=tmp).stdout.strip()

    # A builder's finished branch, carrying one file.
    git("checkout", "-q", "-b", "worker", cwd=tmp, check=True)
    with open(os.path.join(tmp, "delivered.txt"), "w") as f:
        f.write("the builder's work\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "E9-T1: deliver", cwd=tmp, check=True)
    git("checkout", "-q", base, cwd=tmp, check=True)
    return base


def run(tmp, *args):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    p = subprocess.run(["bash", SCRIPT, *args], cwd=tmp, capture_output=True,
                       text=True, env=env)
    return p.returncode, p.stdout + p.stderr


def status_of(tmp, ticket="E9-T1"):
    with open(os.path.join(tmp, "planning", "boards", "fixture.md")) as f:
        for line in f:
            if ticket in line and "status:" in line:
                return line.rsplit("status:", 1)[1].strip()
    return None


results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:300]}")


print("merge-ticket fixtures\n")

# 1. The plain case: merge, verify, record — all in one call.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = run(tmp, "E9-T1", "worker")
    check("one call merges, verifies and records", code == 0, out)
    check("the work actually landed",
          os.path.isfile(os.path.join(tmp, "delivered.txt")), out)
    check("the board says built", status_of(tmp) == "built", f"got {status_of(tmp)}")

# 2. THE point of the exercise: an agent died after merging, before recording.
#    Re-running must resume, not re-merge.
with tempfile.TemporaryDirectory() as tmp:
    base = build_repo(tmp)
    git("merge", "--no-ff", "--no-edit", "worker", cwd=tmp, check=True)   # the crash state
    before = git("rev-parse", "HEAD", cwd=tmp).stdout.strip()
    merges_before = git("rev-list", "--count", "--merges", "HEAD", cwd=tmp).stdout.strip()
    code, out = run(tmp, "E9-T1", "worker")
    after = git("rev-parse", "HEAD", cwd=tmp).stdout.strip()
    merges_after = git("rev-list", "--count", "--merges", "HEAD", cwd=tmp).stdout.strip()
    check("a merged-but-unrecorded ticket is resumed", code == 0, out)
    check("it says so rather than merging twice", "already merged" in out, out)
    # HEAD does move: advance-status.py now commits the board and ledgers itself,
    # so recording the ticket is a commit of its own. What must not happen is the
    # branch being merged a second time — counted directly rather than inferred
    # from HEAD standing still, which stopped being true once recording started
    # leaving a trace of its own.
    check("no second merge commit is created", merges_before == merges_after,
          f"{merges_before} -> {merges_after} merges ({before[:8]} -> {after[:8]})")
    check("the recording commit builds on the merge, never replaces it",
          git("merge-base", "--is-ancestor", before, after, cwd=tmp).returncode == 0,
          f"{before[:8]} is not an ancestor of {after[:8]}")
    check("and it ends up recorded", status_of(tmp) == "built", f"got {status_of(tmp)}")

# 3. Running it twice over must be harmless.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    run(tmp, "E9-T1", "worker")
    code, out = run(tmp, "E9-T1", "worker")
    check("re-running a completed merge is a no-op", code == 0 and "already 'built'" in out, out)

# 4. A red tree must not be recorded — the whole safety argument rests on this.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, sensors=SENSORS_RED)
    code, out = run(tmp, "E9-T1", "worker")
    check("a red sensor run refuses to record", code == 1, out)
    check("the board is left un-advanced", status_of(tmp) == "building",
          f"got {status_of(tmp)}")
    check("the merge is left in place, not rolled back",
          os.path.isfile(os.path.join(tmp, "delivered.txt")), out)
    check("and it says how to resume", "re-run this exact command" in out, out)

# 5. Refusals that prevent silent damage.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    code, out = run(tmp, "E9-T1", "no-such-branch")
    check("a missing branch is refused", code == 1 and "does not exist" in out, out)
    code, out = run(tmp, "not-a-ticket", "worker")
    check("a malformed ticket id is refused", code == 1 and "not a ticket id" in out, out)
    code, out = run(tmp, "E9-T1")
    check("a missing argument is refused", code == 1 and "usage:" in out, out)

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} merge-ticket fixtures pass")
