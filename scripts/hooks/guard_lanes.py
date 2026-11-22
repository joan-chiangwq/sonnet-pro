#!/usr/bin/env python3
"""PreToolUse (Edit|Write|NotebookEdit|Bash): each role stays in its lane.

Files:
  builder   may not touch the acceptance tests or the harness
  reviewer  may write only acceptance tests (and docs); no app code, no harness
  session   conducts: no app code, no acceptance tests (harness and docs are fine)
  others    (helper subagents, unknown) no code, tests or harness at all
The same rules apply to what a `git commit` records, which catches files
written through the shell.

Commands:
  approve / owner     the owner types these (`! python3 scripts/move.py approve`);
                      refused from every agent, the session included
  verdict / rebar     reviewer only
  ship / bar          session only
Merge commits that bring main in are exempt from the file lanes: that work
already shipped.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _hook import MAIN, bare, classify, deny, kit, read_input, identity, rel, staged  # noqa: E402

RULE = "guard_lanes"
ALLOWED = {
    "builder": {"code", "doc"},
    "reviewer": {"acceptance", "doc"},
    MAIN: {"harness", "doc"},
}
OWNER_ONLY = re.compile(r"scripts/move\.py\s+(approve|owner)\b")
SESSION_ONLY = re.compile(r"scripts/move\.py\s+S\d+\s+bar\b|scripts/ship\.py")
REVIEWER_ONLY = re.compile(r"scripts/move\.py\s+(verdict|rebar)\b")
COMMIT_RE = re.compile(r"\bgit\s+(-C\s+\S+\s+)?commit\b")


def allowed(who):
    return ALLOWED.get(who, {"doc"})


def check_path(who, path_, cfg):
    kind = classify(path_, cfg)
    if kind == "records":
        return None  # protect_board owns these
    if kind not in allowed(who):
        hint = {"acceptance": "only the reviewer writes the bar",
                "harness": "only the session changes the kit, with the owner",
                "code": "app code is the builder's job — dispatch the builder"}[kind]
        return f"{who} may not change {path_} ({kind}): {hint}."
    return None


def main():
    data = read_input()
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    who = identity(data)
    try:
        cfg = kit.config()
    except kit.KitError as exc:
        deny(RULE, str(exc), "config", who)

    if tool in ("Edit", "Write", "NotebookEdit"):
        path_ = rel(ti.get("file_path") or ti.get("notebook_path") or "")
        if path_ is None:
            sys.exit(0)
        problem = check_path(who, path_, cfg)
        if problem:
            deny(RULE, problem, path_, who)
        sys.exit(0)

    if tool != "Bash":
        sys.exit(0)
    cmd = bare(ti.get("command", ""))
    if OWNER_ONLY.search(cmd):
        deny(RULE, "approving and restarting are the owner's calls. Ask the owner to type "
             "it themselves, e.g. `! python3 scripts/move.py approve`.", "bash", who)
    if SESSION_ONLY.search(cmd) and who != MAIN:
        deny(RULE, f"{who} ran a session-only command (owner decisions, starting a stage, "
             "shipping). Report back to the session instead.", "bash", who)
    if REVIEWER_ONLY.search(cmd) and who != "reviewer":
        deny(RULE, "only the reviewer records verdicts or re-freezes the bar.", "bash", who)
    if COMMIT_RE.search(cmd) and not kit.merging():
        try:
            files = staged(cmd)
        except kit.KitError as exc:
            deny(RULE, f"could not list the files this commit records ({exc}).", "commit", who)
        for f in files:
            problem = check_path(who, f, cfg)
            if problem:
                deny(RULE, f"commit refused — {problem}", "commit", who)
    sys.exit(0)


if __name__ == "__main__":
    main()
