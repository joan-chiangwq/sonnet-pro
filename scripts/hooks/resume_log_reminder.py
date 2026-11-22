#!/usr/bin/env python3
"""PreToolUse hook on SendMessage: re-inject the logging reminder on resume.

Root cause (found once): a paused pipeline agent is continued by name
via SendMessage, not by a fresh Agent call. gate_dispatch.py's LOG_FOOTER is
only ever injected on the Agent tool matcher, so a resumed agent — same one,
same job, still gated — never sees it again. That's the precise, confirmed
reason six builder dispatches skipped their logging step during an E2b
resume: not a missing instruction in the builder's .md file (WORKFLOW.md is
explicit that agent files carry no logging prose at all; it is meant to be
hook-injected every time), but a hook that simply never fires for this tool.

Mechanics: gate_dispatch.py now records `description -> subagent_type` in
planning/.state/agent_registry.json on every allowed gated dispatch (an
agent's SendMessage name IS the description it launched with — see that
tool's own docs). This hook looks the SendMessage target up in that registry;
if it names a gated pipeline agent, the same LOG_FOOTER is appended to the
outgoing message. Anything else — an unrecognised name, "main", a raw
agentId, a non-pipeline agent — passes untouched.

Fails open on every internal error and on an unrecognised target: a hook that
occasionally misses a reminder is fine, one that blocks a legitimate resume
is not.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gate_dispatch import (  # noqa: E402
    AGENT_REGISTRY, GATED_EXACT, LOG_FOOTER, plog,
)


def main():
    data = json.load(sys.stdin)
    if data.get("tool_name") != "SendMessage":
        return
    ti = data.get("tool_input") or {}
    to = ti.get("to") or ""
    if not to:
        return

    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    path = os.path.join(root, AGENT_REGISTRY)
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        reg = json.load(f)
    if not isinstance(reg, dict):
        return
    sub = reg.get(to)
    if not sub or sub not in GATED_EXACT:
        return

    updated = dict(ti)
    updated["message"] = (ti.get("message") or "") + LOG_FOOTER
    print(json.dumps({
        "suppressOutput": True,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": f"logging reminder re-attached for resumed {sub} '{to}'",
            "updatedInput": updated,
        },
    }))
    plog("hook", "dispatch-resume", to, sub)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        pass
    sys.exit(0)
