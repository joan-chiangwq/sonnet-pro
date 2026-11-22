#!/usr/bin/env python3
"""PreToolUse (Bash): commits say what they did; history is never rewritten;
only ship.py reaches main.

Commits:
  - subject `<emoji> <type>(<scope>): <what>`, the description ≥ 15 characters
  - body: one `- <file> — <why>` line per staged file (why ≥ 10 characters)
  - a ticket scope (S1-T2, Q1) must be the ticket currently 'building'
  - no ticket or stage scopes on main; no --amend (it rewrites evidence)
Pushes: never main, --all, --mirror or a force-push. Branch pushes are fine.
Also refused: reset --hard, clean -f, rebase, checkout/restore that discards work.
"""
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _hook import HEREDOC_RE, bare, deny, kit, read_input, staged  # noqa: E402

RULE = "guard_git"
SUBJECT_RE = re.compile(
    r"^\S+ (feat|fix|test|docs|refactor|chore|perf|style|build|ci|revert)"
    r"\(([A-Za-z0-9_.-]+)\)!?: (.+)$")
BODY_RE = re.compile(r"^\s*-\s+(\S+)\s+[—–-]+\s+(.+)$")
TICKET_SCOPE = re.compile(r"^(S\d+-T\d+|Q\d+)$")
STAGE_SCOPE = re.compile(r"^S\d+$")
DESTRUCTIVE = re.compile(
    r"\bgit\s+(reset\s+--hard|clean\s+-\w*f|rebase\b|checkout\s+(--\s+)?\.(\s|$)|"
    r"restore\s+(--\S+\s+)*\.(\s|$)|push\b.*(--force|-f\b|\s\+))")
PUSH_MAIN = re.compile(r"\bgit\s+push\b.*(\bmain\b|\bmaster\b|--all|--mirror)")


def commit_message(command):
    """The message from -m flags or a heredoc fed to -F -; None if unreadable."""
    heredoc = HEREDOC_RE.search(command)
    if heredoc and re.search(r"(-F|--file)[ =]-", command):
        body = heredoc.group(0).split("\n", 1)[1]
        return body.rsplit("\n", 1)[0].strip("\n")
    try:
        tokens = shlex.split(command)
    except ValueError:
        return None
    parts = [tokens[i + 1] for i, t in enumerate(tokens[:-1]) if t in ("-m", "--message")]
    return "\n\n".join(parts) if parts else None


MERGE_RE = re.compile(r"^\S+ merge\(([A-Za-z0-9_.-]+)\): .{10,}$")


def check_commit(command):
    if "--amend" in command:
        return "--amend rewrites a recorded commit; make a new commit instead."
    msg = commit_message(command)
    if msg is None:
        return "write the message with -m (or -F - and a heredoc) so it can be checked."
    lines = msg.strip().splitlines()
    if kit.merging():  # finishing `move.py catchup`: the files came from main
        if lines and MERGE_RE.match(lines[0]):
            return None
        return "finish the merge with `🔀 merge(<id>): bring main in`."
    m = SUBJECT_RE.match(lines[0]) if lines else None
    if not m:
        return "subject must be `<emoji> <type>(<scope>): <what>`, e.g. " \
               "`✨ feat(S1-T2): add the item list screen`."
    scope, desc = m.group(2), m.group(3)
    if len(desc) < 15 or len(lines[0]) > 72:
        return "subject: describe the change in 15+ characters, 72 max overall."
    files = staged(command)
    named = {os.path.basename(b.group(1)) for b in map(BODY_RE.match, lines[1:])
             if b and len(b.group(2)) >= 10}
    missing = [f for f in files if os.path.basename(f) not in named]
    if missing:
        return "body needs a `- <file> — <why, 10+ chars>` line for: " + ", ".join(missing[:6])
    branch = kit.branch()
    if branch == kit.config()["main_branch"] and (TICKET_SCOPE.match(scope) or STAGE_SCOPE.match(scope)):
        return f"ticket and stage work never commits on {branch}; it ships via ship.py."
    if TICKET_SCOPE.match(scope):
        _, state = kit.load()
        rec = state["items"].get(scope)
        if not rec or rec["status"] != "building":
            return f"{scope} isn't the ticket being built (`move.py {scope} building` first)."
    return None


def main():
    data = read_input()
    if data.get("tool_name") != "Bash":
        sys.exit(0)
    raw = (data.get("tool_input") or {}).get("command", "")
    cmd = bare(raw)
    if DESTRUCTIVE.search(cmd):
        deny(RULE, "that git command throws work or history away. Make a new commit instead; "
             "if work truly must be discarded, ask the owner.", "git")
    bare_push = re.search(r"\bgit\s+push\s*(-u\s+)?(origin\s*)?$", cmd.strip())
    if PUSH_MAIN.search(cmd) or (bare_push and kit.branch() == kit.config()["main_branch"]):
        deny(RULE, "nothing is pushed to main by hand; `python3 scripts/ship.py <id>` does it "
             "after the checks and records.", "push")
    if re.search(r"\bgit\s+(-C\s+\S+\s+)?commit\b", cmd):
        try:
            problem = check_commit(raw)
        except kit.KitError as exc:
            problem = f"could not check the commit ({exc})."
        if problem:
            deny(RULE, problem, "commit")
    sys.exit(0)


if __name__ == "__main__":
    main()
