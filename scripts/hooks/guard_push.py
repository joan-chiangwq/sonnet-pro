#!/usr/bin/env python3
"""PreToolUse hook on Bash: pushes happen through the harness, in order.

Why. Two things went wrong in real use of this workflow. Code was pushed to
`main` and the pipeline records accounting for it (status transition, board
update, release note) were committed *after* the push — so the remote showed
shipped code whose own board still read unreleased. And the git rules around
pushing lived in prose, which is exactly where rules skip.

Three refusals, all with the sanctioned path named:

  1. `git push` of `main` (or --all/--mirror) by an agent is always refused —
     the release script (`scripts/release-epic.sh`) is the one path to the
     trunk, because it is what guarantees records -> merge -> push ordering.
     (The script itself runs git directly, not through the agent Bash tool,
     so this hook never blocks it.)
  2. Any `git push` while pipeline records (planning/, CHANGELOG.md) are
     uncommitted is refused — that is the exact observed failure shape:
     pushing first, recording after.
  3. Any force-push (`--force`, `-f`, `+ref`) is refused outright — shared
     history is never rewritten (WORKFLOW.md §8).

A feature-branch push with clean records is allowed: that is the standing
device-check exception, and it is the owner-facing path.

Fail-open on internal errors: like the other coordination hooks, a bug here
must not brick every Bash call — the permission deny-list and the release
script's own checks are the backstop.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cmdcwd  # noqa: E402  (a command's own cd / git -C)


def plog(root, event, ref, note=""):
    try:
        import datetime
        d = os.path.join(root, "planning", ".state")
        os.makedirs(d, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(d, "pipeline.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts}|hook|{event}|{ref}|{' '.join(str(note).split())}\n")
    except Exception:
        pass


def resolve_root(payload):
    """The repo the command will actually run in — payload cwd first, then the
    process cwd, and CLAUDE_PROJECT_DIR last (it is the one that is wrong in a
    worktree; same ordering lesson as guard_commit_scope)."""
    named = cmdcwd.command_dir((payload.get("tool_input") or {}).get("command"),
                               payload.get("cwd"))
    for cand in (named, payload.get("cwd"), os.getcwd(),
                 os.environ.get("CLAUDE_PROJECT_DIR")):
        if not cand or not os.path.isdir(cand):
            continue
        try:
            top = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"], cwd=cand,
                capture_output=True, text=True, timeout=10)
            if top.returncode == 0:
                return top.stdout.strip()
        except Exception:
            continue
    return None


def deny(reason):
    print(reason, file=sys.stderr)
    sys.exit(2)


PUSH_RE = re.compile(r"\bgit\s+([\w.-]+=\S+\s+)*push\b")
MAIN_RE = re.compile(
    r"\bgit\s+push\b[^|;&\n]*(\bmain\b|--all\b|--mirror\b)")
FORCE_RE = re.compile(
    r"\bgit\s+push\b[^|;&\n]*(--force(-with-lease)?\b|\s-f\b|\s\+\S+)")


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    try:
        command = (payload.get("tool_input") or {}).get("command", "") or ""
        if not PUSH_RE.search(command):
            sys.exit(0)

        root = resolve_root(payload)

        if FORCE_RE.search(command):
            if root:
                plog(root, "deny", "push", "force-push refused")
            deny("PUSH GUARD: force-push refused — shared history is never "
                 "rewritten (WORKFLOW.md §8). Merge or add commits instead.")

        if MAIN_RE.search(command):
            if root:
                plog(root, "deny", "push", "ad-hoc push of main refused")
            deny("PUSH GUARD: main is pushed only by the release script, "
                 "which lands the records with the code and pushes last:\n"
                 "  bash scripts/release-epic.sh <E<n>>\n"
                 "An ad-hoc push of main is how shipped code once reached the "
                 "remote before the records that account for it.")

        # Any other push (a feature branch, the device-check exception):
        # allowed only when the pipeline records are already committed.
        if root:
            st = subprocess.run(
                ["git", "status", "--porcelain", "--", "planning",
                 "CHANGELOG.md"],
                cwd=root, capture_output=True, text=True, timeout=10)
            # Runtime state (the pipeline log, the sensor cache) is not a
            # record — it is gitignored in a configured project, and this
            # hook's own logging must never make the tree read as dirty.
            lines = [ln for ln in st.stdout.splitlines()
                     if ln.strip() and "planning/.state" not in ln]
            if st.returncode == 0 and lines:
                plog(root, "deny", "push", "records uncommitted")
                deny("PUSH GUARD: pipeline records under planning/ (or "
                     "CHANGELOG.md) are uncommitted. Commit the records "
                     "first — the push comes after the recording, never "
                     "before. Then re-run the same push.")
        sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)  # fail open — coordination aid, not the last line


if __name__ == "__main__":
    main()
