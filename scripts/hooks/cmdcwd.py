"""Where a Bash command will really run its git — for the commit/push guards.

A hook's payload `cwd` is the session's folder. An agent working in a parallel
feature's worktree (owner ruling 2026-10-29) cannot move that folder: each Bash
call starts back in the project root and reaches its worktree with a leading
`cd <path> &&` or with `git -C <path>`. Read from the payload alone, the guard
judged the worktree's commit against the root checkout's staged files — and
refused E3a-T1's commit over E2b's work. This returns the directory the command
names, so the guards look at the tree git will actually commit.
"""
import os
import re
import shlex

CD_RE = re.compile(r"^\s*cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)\s*(?:&&|;)")
GIT_C_RE = re.compile(r"\bgit\s+-C\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)")


def command_dir(command, base=None):
    """The directory a leading `cd X &&` or a `git -C X` names, or None."""
    for rx in (GIT_C_RE, CD_RE):
        m = rx.search(command or "")
        if m:
            raw = m.group(1)
            try:
                raw = shlex.split(raw)[0]
            except ValueError:
                pass
            path = os.path.expanduser(raw)
            if not os.path.isabs(path) and base:
                path = os.path.join(base, path)
            if os.path.isdir(path):
                return path
    return None
