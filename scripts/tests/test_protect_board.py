#!/usr/bin/env python3
"""Fixtures for the board-protection hook: what it must deny, what it must allow.

Run: python3 scripts/tests/test_protect_board.py

The hook guards the substrate the whole state machine rests on, so both
directions matter. Denying too little lets an agent forge a status; denying too
much froze any prose that merely mentioned one — which is what these fixtures
were written for, after a release-note-shaped edit was refused.
"""
import json
import os
import tempfile
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(os.path.dirname(HERE), "hooks", "protect_board.py")
BOARD = "/repo/planning/boards/01-foundation.md"
INDEX = "/repo/planning/BOARD.md"

# Overwrite protection turns on the target existing, so those two cases point at
# the real files rather than a synthetic path the hook would read as creation.
_ROOT = os.path.dirname(os.path.dirname(HERE))
REAL_INDEX = os.path.join(_ROOT, "planning", "BOARD.md")
# The kit ships with an empty boards/ directory, so the test lays down a
# scratch board for the overwrite-deny case and removes it afterwards.
REAL_BOARD = os.path.join(_ROOT, "planning", "boards", "zz-fixture-board.md")

DENY, ALLOW = "deny", "allow"

CASES = [
    # --- must DENY: real status fields being hand-edited ---
    (DENY, "epic status changed on its Goal line", "Edit", BOARD,
     "Goal: stand it up   Status: draft", "Goal: stand it up   Status: building"),
    (DENY, "ticket status changed on its ticket line", "Edit", BOARD,
     "- [ ] E1-T4 the model — deps: [E1-T0] — status: planned",
     "- [ ] E1-T4 the model — deps: [E1-T0] — status: built"),
    (DENY, "epic status silently removed", "Edit", BOARD,
     "Goal: stand it up   Status: draft", "Goal: stand it up"),
    (DENY, "overwriting an existing feature board", "Write", REAL_BOARD, None, None),
    (DENY, "overwriting the existing index", "Write", REAL_INDEX, None, None),
    (DENY, "new epic smuggled in pre-advanced", "Edit", BOARD,
     "", "### E2 — Auth\nGoal: sign in   Status: building"),
    (DENY, "new ticket smuggled in pre-advanced", "Edit", BOARD,
     "", "- [ ] E2-T1 sign-in screen — deps: [E2-T0] — status: built"),

    # --- must ALLOW: everything that isn't a live status field ---
    (ALLOW, "prose mentioning a status (release note)", "Edit", BOARD,
     "## Release", "## Release\nShipped once with the epic at Status: released."),
    (ALLOW, "changelog prose naming both kinds", "Edit", BOARD,
     "old note", "drafted with epic at Status: draft and tickets at status: planned"),
    (ALLOW, "ticket-format documentation inside a fenced block", "Edit", INDEX,
     "```\nGoal: <one line>   Status: draft | planned\n```",
     "```\nGoal: <one line>   Status: draft | planned | released\n```"),
    (ALLOW, "new epic at the entry state", "Edit", BOARD,
     "", "### E2 — Auth\nGoal: sign in   Status: draft"),
    (ALLOW, "new ticket at the entry state", "Edit", BOARD,
     "", "- [ ] E2-T1 sign-in screen — deps: [E2-T0] — status: planned"),
    (ALLOW, "editing a ticket spec without touching its status", "Edit", BOARD,
     "Spec: build the thing", "Spec: build the thing, carefully"),
    (ALLOW, "unrelated file is ignored entirely", "Write", "/repo/lib/main.dart",
     None, None),
    (ALLOW, "unrelated file with status-shaped prose", "Edit", "/repo/README.md",
     "Goal: x   Status: draft", "Goal: x   Status: released"),
]

# Creating a board is a different act from overwriting one, and only the second
# is dangerous. Before the per-feature split there was one board, it always
# existed, and "never Write a board" was shorthand for "never clobber it".
# Afterwards the same rule meant no feature could ever get a board, and
# product-manager routed around the hook — worse than no hook. These fixtures
# pin the distinction so it cannot regress into either extreme.
NEW_BOARD_OK = """# Board — 04 Sync

### E4 — Sync   [source: planning/prds/04-sync.md]
Goal: make the cache and the server agree   Status: draft

- [ ] E4-T0 wire acceptance cases — deps: [] — status: planned
- [ ] E4-T1 push adapter — deps: [E4-T0] — status: planned
"""

NEW_BOARD_PREADVANCED_EPIC = NEW_BOARD_OK.replace("Status: draft", "Status: building")
NEW_BOARD_PREADVANCED_TICKET = NEW_BOARD_OK.replace(
    "E4-T1 push adapter — deps: [E4-T0] — status: planned",
    "E4-T1 push adapter — deps: [E4-T0] — status: built")

CREATE_CASES = [
    (ALLOW, "creating a board that does not exist yet, at entry states",
     "/repo/planning/boards/04-sync.md", NEW_BOARD_OK),
    (DENY, "creating a board with its epic pre-advanced",
     "/repo/planning/boards/04-sync.md", NEW_BOARD_PREADVANCED_EPIC),
    (DENY, "creating a board with a ticket pre-advanced",
     "/repo/planning/boards/04-sync.md", NEW_BOARD_PREADVANCED_TICKET),
    (ALLOW, "creating a board with no status fields at all",
     "/repo/planning/boards/05-views.md", "# Board — 05\n\nnothing yet.\n"),
]


# The hook logs every denial to $CLAUDE_PROJECT_DIR/planning/.state/pipeline.log,
# resolving that variable at call time. These fixtures sandboxed their *files*
# but not that variable, so every run appended ten synthetic 'deny' lines — for a
# fixture board, 04-sync.md, that does not exist — to the real pipeline log. That
# log is the audit trail qa-engineer reads to check pipeline compliance, so the
# test suite was quietly manufacturing evidence of denials that never happened.
# Every hook invocation below now runs with the variable pointed at a sandbox.
LOG_SANDBOX = None


def hook_env():
    return dict(os.environ, CLAUDE_PROJECT_DIR=LOG_SANDBOX)


def run(tool, path, old, new):
    ti = {"file_path": path}
    if tool == "Write":
        ti["content"] = "x"
    else:
        ti["old_string"] = old or ""
        ti["new_string"] = new or ""
    payload = json.dumps({"tool_name": tool, "tool_input": ti})
    p = subprocess.run([sys.executable, HOOK], input=payload,
                       capture_output=True, text=True, env=hook_env())
    return DENY if p.returncode == 2 else ALLOW


def main():
    global LOG_SANDBOX
    made_board = not os.path.exists(REAL_BOARD)
    if made_board:
        with open(REAL_BOARD, "w") as fh:
            fh.write("### E9 — Fixture\nGoal: exist   Status: draft\n")
    try:
        with tempfile.TemporaryDirectory() as log_dir:
            LOG_SANDBOX = log_dir
            _main()
    finally:
        if made_board:
            os.unlink(REAL_BOARD)


def _main():
    failures = []
    for expected, name, tool, path, old, new in CASES:
        actual = run(tool, path, old, new)
        ok = actual == expected
        print(f"  {'PASS' if ok else 'FAIL'}  [{expected:<5}] {name}")
        if not ok:
            failures.append(f"{name}: expected {expected}, got {actual}")

    # Creation cases need a path that genuinely does not exist on disk, since
    # the rule now turns on existence.
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "planning/boards"), exist_ok=True)
        for expected, name, rel, content in CREATE_CASES:
            target = os.path.join(tmp, rel.replace("/repo/", ""))
            payload = json.dumps({"tool_name": "Write",
                                  "tool_input": {"file_path": target,
                                                 "content": content}})
            p = subprocess.run([sys.executable, HOOK], input=payload,
                               capture_output=True, text=True, env=hook_env())
            actual = DENY if p.returncode == 2 else ALLOW
            ok = actual == expected
            print(f"  {'PASS' if ok else 'FAIL'}  [{expected:<5}] {name}")
            if not ok:
                failures.append(f"{name}: expected {expected}, got {actual}")

        # And once it exists, overwriting it must be refused again.
        existing = os.path.join(tmp, "planning/boards/04-sync.md")
        with open(existing, "w") as f:
            f.write(NEW_BOARD_OK)
        payload = json.dumps({"tool_name": "Write",
                              "tool_input": {"file_path": existing,
                                             "content": NEW_BOARD_OK}})
        p = subprocess.run([sys.executable, HOOK], input=payload,
                           capture_output=True, text=True, env=hook_env())
        ok = p.returncode == 2
        print(f"  {'PASS' if ok else 'FAIL'}  [deny ] the same board, once it exists, may not be overwritten")
        if not ok:
            failures.append("overwrite-after-create was allowed")

    print()
    if failures:
        print(f"{len(failures)} of {len(CASES)} failed:", file=sys.stderr)
        for f in failures:
            print(f"  {f}", file=sys.stderr)
        sys.exit(1)
    print(f"all {len(CASES) + len(CREATE_CASES) + 1} board-protection fixtures pass")


if __name__ == "__main__":
    main()
