#!/usr/bin/env python3
"""PreToolUse hook on Edit/Write: status fields on the boards change only via
scripts/advance-status.py (state machine + evidence + bounce cap).

Guards the board index (planning/BOARD.md) and every per-feature board
(planning/boards/*.md) alike — see scripts/boards.py. A new feature board is
protected the moment it is created, with no edit to this hook: the check is on
the path shape, not a list of filenames. That matters, because the whole state
machine rests on statuses being unforgeable, and a board file this hook did not
recognize would be an unprotected one.

Rules:
- Write of a board that already exists is denied (that is a wholesale
  rewrite). Write of one that does not is **allowed**, provided every status in
  it starts at an entry state — that is how a feature's board is born.
- Edit that changes an existing Status:/status: value is denied.
- Edit that inserts new status fields is allowed only at the entry state for
  that kind: epic `Status:` fields must be `draft`, ticket `status:` fields
  must be `planned` — checked separately by case, so an epic can't be smuggled
  in pre-advanced at `planned`.
- Internal errors fail closed when the raw input mentions BOARD.md, and fail
  open otherwise (a hook bug must not brick every edit in the session).
Denials are logged to planning/.state/pipeline.log. Other files pass untouched.
"""
import datetime
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import boards  # noqa: E402  (scripts/ added to the path above)

# A status *field* has exactly two shapes on a board (BOARD.md "Ticket format"):
# the epic's, on its 'Goal: ...   Status: <s>' line or alone at line start, and a
# ticket's, on its '- [ ] E<n>-T<m> ... status: <s>' line. Matching those shapes
# rather than the bare word is what lets prose mention a status without freezing
# the region — a release note saying "epic at Status: released" is commentary,
# not state, and the hook must not confuse the two. Fenced code blocks are
# stripped first so the ticket-format documentation isn't read as live fields.
FENCE_RE = re.compile(r"^```.*?^```", re.M | re.S)
EPIC_STATUS_RE = re.compile(r"^(?:Goal:.*?\s)?Status:\s*([a-zA-Z-]+)", re.M)
TICKET_STATUS_RE = re.compile(
    r"^\s*-\s*\[[ xX]\]\s*E\d+[a-z]?-T\d+\b.*?\bstatus:\s*([a-zA-Z-]+)", re.M)
EPIC_ENTRY = {"draft"}
TICKET_ENTRY = {"planned"}


def status_fields(text):
    """Every real status field in a chunk of board text, epics then tickets.

    Returns a list of (kind, value) so a comparison catches a changed value, a
    removed field, and a field that changed kind.
    """
    body = FENCE_RE.sub("", text or "")
    return ([("epic", s) for s in EPIC_STATUS_RE.findall(body)]
            + [("ticket", s) for s in TICKET_STATUS_RE.findall(body)])


def plog(actor, event, ref, note=""):
    try:
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        d = os.path.join(root, "planning", ".state")
        os.makedirs(d, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(d, "pipeline.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts}|{actor}|{event}|{ref}|{' '.join(str(note).split())}\n")
    except Exception:
        pass


def _resolve(path):
    """Absolute path for an existence check, whatever form the tool used.

    Relative paths resolve against the project root rather than the hook's own
    working directory, which is not guaranteed to be the repo.
    """
    if os.path.isabs(path):
        return path
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    return os.path.join(root, path)


# Circuit breaker for deny storms. The E1 build produced 2,094 denials in two
# days — bursts of 49 in a single minute — because agents retried the same
# blocked edit over and over, each attempt burning tokens on the call, the
# denial, and the rethink. The denial text alone did not break the loop; an
# explicit escalating STOP does. Streaks are tracked per (file, message) in
# planning/.state/deny-streak.json and expire after two hours, so a legitimate
# later attempt in a new context starts a fresh count.
STREAK_TTL = 7200
STREAK_TRIP = 3


def _streak(ref, msg):
    """Return escalation text once the same denial has fired STREAK_TRIP times.

    Every failure path returns "" — the breaker is an extra sentence on a
    denial that is happening anyway, and must never be able to block or brick
    anything on its own.
    """
    try:
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        d = os.path.join(root, "planning", ".state")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "deny-streak.json")
        now = time.time()
        data = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                data = {}
        key = f"{ref}|{msg[:60]}"
        prev = data.get(key) or {}
        fresh = isinstance(prev, dict) and now - prev.get("ts", 0) <= STREAK_TTL
        count = (prev.get("count", 0) + 1) if fresh else 1
        data[key] = {"count": count, "ts": now}
        data = {k: v for k, v in data.items()
                if isinstance(v, dict) and now - v.get("ts", 0) <= STREAK_TTL}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, path)
        if count >= STREAK_TRIP:
            return (f" STOP: this same edit has now been denied {count} times. "
                    "Retrying it will never succeed — the hook is deterministic. "
                    "Do not attempt this edit again in any form; use the script "
                    "the message names, or report the blocker and move on.")
    except Exception:
        pass
    return ""


def deny(msg, ref="BOARD.md"):
    plog("hook", "deny", ref, msg[:80])
    print(f"BOARD PROTECTION: {msg}{_streak(ref, msg)}", file=sys.stderr)
    sys.exit(2)


def main(raw):
    data = json.loads(raw)
    ti = data.get("tool_input") or {}
    path = (ti.get("file_path") or "").replace(os.sep, "/")
    if not boards.is_board_path(path):
        sys.exit(0)
    boards.adopt_worktree(path)
    ref = os.path.basename(path)

    tool = data.get("tool_name")
    if tool == "Write":
        # Creating a board and overwriting one are different acts, and only the
        # second is dangerous. Before the board was split per feature there was
        # exactly one, it always existed, and "never Write a board" was a fine
        # shorthand for "never clobber it". Afterwards that same rule silently
        # meant "no feature may ever get a board", and product-manager had to
        # stage the file elsewhere and copy it in — routing around the hook,
        # which is worse than the hook not existing.
        if os.path.exists(_resolve(path)):
            deny(f"{ref} already exists — Write would replace it wholesale. Use Edit "
                 "for scoped changes and scripts/advance-status.py for status "
                 "transitions.", ref)
        # A new board may only be born at the entry states. This is the same
        # check an Edit inserting new status fields gets, applied to the whole
        # file, so a board cannot be created with its work pre-advanced.
        created = status_fields(ti.get("content") or "")
        bad_epic = [s for kind, s in created
                    if kind == "epic" and s.lower() not in EPIC_ENTRY]
        bad_ticket = [s for kind, s in created
                      if kind == "ticket" and s.lower() not in TICKET_ENTRY]
        if bad_epic or bad_ticket:
            deny(f"a new board starts at the entry states — epics at "
                 f"'Status: draft', tickets at 'status: planned'. Found "
                 f"{sorted(set(bad_epic + bad_ticket))}. Advance from there with "
                 "scripts/advance-status.py.", ref)
        sys.exit(0)
    if tool == "Edit":
        old_s = ti.get("old_string") or ""
        new_s = ti.get("new_string") or ""
        old = status_fields(old_s)
        new = status_fields(new_s)
        if old:
            if old != new:
                deny(f"status transitions in {ref} go through scripts/advance-status.py "
                     "(state machine + evidence checks + bounce cap), not direct edits", ref)
        elif new:
            bad_epic = any(s.lower() not in EPIC_ENTRY
                           for kind, s in new if kind == "epic")
            bad_ticket = any(s.lower() not in TICKET_ENTRY
                             for kind, s in new if kind == "ticket")
            if bad_epic or bad_ticket:
                deny("new epics start at 'Status: draft' and new tickets at "
                     "'status: planned'; advance from there with scripts/advance-status.py",
                     ref)
    sys.exit(0)


if __name__ == "__main__":
    raw_input_ = ""
    try:
        raw_input_ = sys.stdin.read()
        main(raw_input_)
    except SystemExit:
        raise
    except Exception as e:
        # Fail closed for anything that looks like a board, open for everything
        # else — a hook bug must not brick every edit in the session, but it
        # must never wave through an unchecked status edit either. Matched on
        # the raw payload because the parse itself may be what failed.
        if "BOARD.md" in raw_input_ or "planning/boards/" in raw_input_:
            plog("hook", "deny", "board", f"internal error: {type(e).__name__}")
            print(f"BOARD PROTECTION: internal hook error ({type(e).__name__}: {e}) — "
                  "failing closed for board files; fix scripts/hooks/protect_board.py",
                  file=sys.stderr)
            sys.exit(2)
        sys.exit(0)  # unrelated file + broken hook: don't brick the session
