#!/usr/bin/env python3
"""PreToolUse hook on Edit/Write: a PRD is frozen while its Gate 2 is open.

Why. E2's Gate-2 review ran eight rounds, and one structural reason was that
the PRD kept changing *between* reviewer passes — a descope, finding-fixes,
ticket-text reconciliation, some thirty edits in one morning. Every re-review
therefore ran against a moving target, legitimately found new things, and the
gate could not converge. Review convergence requires a stable artifact.

Rule: while any epic sits at `Status: planned` (build plan drafted, Gate-2
review open), the PRD it sources from — and the master PRD, which every
feature PRD inherits from — may not be edited. The sanctioned path when a
Gate-2 finding genuinely requires a PRD change:

    python3 scripts/advance-status.py suspend <prd-key> "<reason>"
    ... batch EVERY PRD change in one pass; re-confirm with the user if material
    python3 scripts/advance-status.py resume <prd-key>
    ... then ONE plan revision and ONE re-review

The suspension flag lives in planning/.state/gates.json (gate2_suspended).

Fail-open on internal errors: this hook is a coordination aid, not an
integrity guarantee (statuses have their own fail-closed hook), and a bug
here must not brick the product-manager's normal document work.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import boards  # noqa: E402  (scripts/ added to the path above)

EPIC_HEADER_RE = re.compile(
    r"^###\s+(E\d+[a-z]?)\s*—.*?\[source:\s*([\w./-]+)\]", re.M)


def plog(event, ref, note=""):
    try:
        import datetime
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        d = os.path.join(root, "planning", ".state")
        os.makedirs(d, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(d, "pipeline.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts}|hook|{event}|{ref}|{' '.join(str(note).split())}\n")
    except Exception:
        pass


def epics_at_planned(root):
    """Every epic currently at Status: planned, with its source PRD key."""
    out = []
    for path in boards.board_files(root):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        for m in EPIC_HEADER_RE.finditer(text):
            epic, src = m.group(1), m.group(2)
            block_m = boards.epic_block_re(epic).search(text)
            if not block_m:
                continue
            sm = re.search(r"Status:\s*([a-z-]+)", block_m.group(1))
            if sm and sm.group(1) == "planned":
                key = os.path.basename(src)
                out.append((epic, key[:-3] if key.endswith(".md") else key))
    return out


def suspended(root, key):
    try:
        with open(os.path.join(root, "planning", ".state", "gates.json"),
                  encoding="utf-8") as f:
            return bool(json.load(f).get(key, {}).get("gate2_suspended"))
    except Exception:
        return False


def main():
    data = json.load(sys.stdin)
    if data.get("tool_name") not in ("Edit", "Write"):
        sys.exit(0)
    path = ((data.get("tool_input") or {}).get("file_path") or "").replace(os.sep, "/")
    boards.adopt_worktree(path)
    is_master = path.endswith("docs/PRD.md")
    is_feature = ("/planning/prds/" in path or path.startswith("planning/prds/")) \
        and path.endswith(".md")
    if not (is_master or is_feature):
        sys.exit(0)

    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    open_gates = epics_at_planned(root)
    if not open_gates:
        sys.exit(0)

    scope = "master-prd" if is_master else os.path.basename(path)[:-3]
    if is_master:
        # The master is upstream of every feature PRD: frozen while any Gate 2
        # is open, unless that epic's source PRD is under suspension.
        blocking = [(e, k) for e, k in open_gates if not suspended(root, k)]
    else:
        key = os.path.basename(path)[:-3]
        blocking = [(e, k) for e, k in open_gates
                    if k == key and not suspended(root, k)]
    if not blocking:
        sys.exit(0)

    epics = ", ".join(f"{e} (source: {k})" for e, k in blocking)
    plog("deny", scope, f"PRD frozen: Gate 2 open on {epics}"[:80])
    print(
        f"PRD FREEZE: {scope} is frozen while Gate 2 is open on {epics}. "
        "A PRD that changes between reviewer rounds makes every re-review run "
        "against a moving target — that is how E2's Gate 2 took eight rounds. "
        "If this change is genuinely needed now: "
        f"`python3 scripts/advance-status.py suspend {blocking[0][1]} \"<reason>\"`, "
        "batch EVERY PRD change in one pass (re-confirm with the user if "
        "material), then `resume` — followed by ONE plan revision and ONE "
        "re-review. If it can wait, note it on the feature board and apply it "
        "after the gate closes.",
        file=sys.stderr)
    sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        # Fail open: a broken coordination hook must not brick document work.
        plog("note", "freeze_prd", f"internal error: {type(e).__name__}")
        sys.exit(0)
