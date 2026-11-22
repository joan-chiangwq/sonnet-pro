#!/usr/bin/env python3
"""PreToolUse hook on Bash: a builder's commit must say what it actually did.

Why. In real use of this workflow, builders under-recorded their work: commit
messages too short to tell what changed or which ticket was solved, bodies
missing entirely. The convention ("terse `- <file> — <descriptor>` body") was
prose, and prose skips. The cost lands later, at diff review and QA, when a
human is reconstructing what a dead or finished builder actually did from the
diff alone.

Rule, applied only to ticket-scoped commits (`<emoji> type(E<n>-T<m>): …`):

  1. the subject's description (after the colon) is at least 15 characters —
     "fix" and "wip" do not describe work;
  2. the message has a body, with one `- <file> — <descriptor>` line naming
     every staged file (matched by basename), each descriptor ≥ 10 characters.

Merge commits are exempt (their content is the branches'). Commits without a
ticket scope are not this hook's business — guard_commit_scope.py owns scope
discipline. The message is resolved from `-m` flags or a `-F` file; a message
this hook cannot resolve is left to guard_commit_scope's stricter rules.

Fail-open on internal errors: a recording-quality aid must not brick commits;
the evidence gates behind it (sensors, diff review, QA) still stand.
"""
import json
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cmdcwd  # noqa: E402  (a command's own cd / git -C)

TICKET_SCOPE_RE = re.compile(r"\(?(E\d+[a-z]?-T\d+)\)?:")
MIN_SUBJECT = 15
MIN_DESCRIPTOR = 10


def plog(root, note):
    try:
        import datetime
        d = os.path.join(root, "planning", ".state")
        os.makedirs(d, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(d, "pipeline.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts}|hook|deny|commit-detail|{' '.join(str(note).split())}\n")
    except Exception:
        pass


def resolve_root(payload):
    named = cmdcwd.command_dir((payload.get("tool_input") or {}).get("command"),
                               payload.get("cwd"))
    for cand in (named, payload.get("cwd"), os.getcwd(),
                 os.environ.get("CLAUDE_PROJECT_DIR")):
        if not cand or not os.path.isdir(cand):
            continue
        try:
            top = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                                 cwd=cand, capture_output=True, text=True,
                                 timeout=10)
            if top.returncode == 0:
                return top.stdout.strip()
        except Exception:
            continue
    return None


def resolve_message(command, root):
    """The message git will read: every -m (joined) or the -F file's content.
    None = could not resolve (heredoc etc.) — leave it to the scope guard."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return None
    msgs, i = [], 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("-m", "--message") and i + 1 < len(tokens):
            msgs.append(tokens[i + 1]); i += 2; continue
        if t.startswith("--message="):
            msgs.append(t.split("=", 1)[1]); i += 1; continue
        if t in ("-F", "--file") and i + 1 < len(tokens):
            path = tokens[i + 1]
            if not os.path.isabs(path) and root:
                path = os.path.join(root, path)
            try:
                return open(path, encoding="utf-8").read()
            except OSError:
                return None
        i += 1
    return "\n\n".join(msgs) if msgs else None


def deny(reason):
    print(reason, file=sys.stderr)
    sys.exit(2)


def main():
    try:
        payload = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    try:
        command = (payload.get("tool_input") or {}).get("command", "") or ""
        if not re.search(r"\bgit\b[^|;&\n]*\bcommit\b", command):
            sys.exit(0)
        root = resolve_root(payload)
        if not root:
            sys.exit(0)
        # A merge in progress carries the branches' content; its message is
        # not a work record.
        git_dir = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=root,
                                 capture_output=True, text=True, timeout=10)
        if git_dir.returncode == 0 and os.path.exists(
                os.path.join(root, git_dir.stdout.strip(), "MERGE_HEAD")):
            sys.exit(0)

        message = resolve_message(command, root)
        if message is None:
            sys.exit(0)  # unresolvable: guard_commit_scope owns that case
        lines = message.splitlines() or [""]
        subject = lines[0]
        m = TICKET_SCOPE_RE.search(subject)
        if not m:
            sys.exit(0)  # not a ticket commit — not this hook's business
        ticket = m.group(1)

        description = subject.split(":", 1)[1].strip() if ":" in subject else ""
        body = "\n".join(lines[1:]).strip()

        staged = subprocess.run(["git", "diff", "--cached", "--name-only"],
                                cwd=root, capture_output=True, text=True,
                                timeout=15)
        files = [f for f in staged.stdout.splitlines() if f.strip()] \
            if staged.returncode == 0 else []

        problems = []
        if len(description) < MIN_SUBJECT:
            problems.append(
                f"subject description is {len(description)} chars — say what "
                f"the change does (≥{MIN_SUBJECT} chars), not 'fix' or 'wip'")
        if files and not body:
            problems.append("no body — one `- <file> — <what changed and why>` "
                            "line per staged file")
        for f in files:
            base = os.path.basename(f)
            line = next((ln for ln in lines[1:] if base in ln), None)
            if line is None:
                problems.append(f"staged file not described: {f}")
                continue
            desc = line.split("—", 1)[1].strip() if "—" in line else \
                line.split(base, 1)[1].lstrip(" -–:").strip()
            if len(desc) < MIN_DESCRIPTOR:
                problems.append(f"descriptor for {base} is too thin — say "
                                "what changed in it and why")
        if problems:
            plog(root, f"{ticket}: {len(problems)} recording gap(s)")
            deny("COMMIT DETAIL: this commit under-records the work — the "
                 "next reader (diff review, QA, or whoever salvages a dead "
                 "builder) reconstructs it from the message:\n  - "
                 + "\n  - ".join(problems)
                 + "\nFormat: `<emoji> <type>(" + ticket + "): <what it does>`"
                 " with a `- <file> — <what changed and why>` line per file.")
        sys.exit(0)
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)


if __name__ == "__main__":
    main()
