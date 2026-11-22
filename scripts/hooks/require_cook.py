#!/usr/bin/env python3
"""PreToolUse (Edit|Write|NotebookEdit|Bash): no code is written or committed
until the agent doing it has loaded the coding standards with the `cook` skill
(https://github.com/ndisisnd/cook, shipped in .claude/skills/cook/).

Proof is a `Skill` call naming `cook` (or a `/cook` command) in the transcript
of the agent making the change — a subagent is checked against its own
transcript, never the session's. Code = a file whose extension is listed in
.claude/kit.json `code_exts`. Once a call is known to involve code, any error
reading the transcript denies (fail closed).
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _hook import bare, classify, deny, kit, read_input, rel, staged  # noqa: E402

RULE = "require_cook"
COMMIT_RE = re.compile(r"\bgit\s+(-C\s+\S+\s+)?commit\b")
HOW = ("invoke the `cook` skill first with a one-line summary of the task (stack + area), "
       "read the payload it returns, then retry.")


def is_code(path_, cfg):
    """Source files anywhere (tests and kit scripts included) plus build/config files."""
    return path_ is not None and (os.path.splitext(path_)[1].lower() in cfg["code_exts"]
                                  or classify(path_, cfg) == "code")


def transcript_for(data):
    tp = data.get("transcript_path") or ""
    agent_id = data.get("agent_id") or data.get("agentId")
    if not agent_id:
        return tp
    session_dir = tp[:-len(".jsonl")] if tp.endswith(".jsonl") else tp
    hits = glob.glob(os.path.join(session_dir, "subagents", f"agent-{agent_id}.jsonl")) or \
        glob.glob(os.path.join(os.path.dirname(tp), "**", f"agent-{agent_id}.jsonl"), recursive=True)
    if not hits:
        raise FileNotFoundError(f"no transcript for agent {agent_id}")
    return hits[0]


def cook_loaded(transcript):
    with open(transcript, encoding="utf-8") as f:
        for line in f:
            if "cook" not in line:
                continue
            try:
                content = (json.loads(line).get("message") or {}).get("content")
            except ValueError:
                continue
            if isinstance(content, str):
                if "<command-name>/cook</command-name>" in content:
                    return True
                continue
            for block in content or []:
                if isinstance(block, dict) and block.get("type") == "tool_use" \
                        and block.get("name") == "Skill":
                    skill = str((block.get("input") or {}).get("skill", ""))
                    if skill == "cook" or skill.endswith(":cook"):
                        return True
    return False


def main():
    data = read_input()
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    try:
        cfg = kit.config()
    except kit.KitError as exc:
        deny(RULE, str(exc), "config")
    if tool in ("Edit", "Write", "NotebookEdit"):
        path_ = rel(ti.get("file_path") or ti.get("notebook_path") or "")
        if not is_code(path_, cfg):
            sys.exit(0)
        ref = path_
    elif tool == "Bash" and COMMIT_RE.search(bare(ti.get("command", ""))):
        try:
            files = [f for f in staged(ti.get("command", "")) if is_code(f, cfg)]
        except kit.KitError as exc:
            deny(RULE, f"could not list the files this commit records ({exc}).", "commit")
        if not files:
            sys.exit(0)
        ref = "commit:" + ",".join(files[:3])
    else:
        sys.exit(0)
    try:
        ok = cook_loaded(transcript_for(data))
    except Exception as exc:  # fail closed: code is involved
        deny(RULE, f"could not verify the coding standards were loaded ({exc}). To proceed, {HOW}", ref)
    if not ok:
        deny(RULE, f"`{ref}` is code and this agent hasn't loaded the coding standards. "
             f"To proceed, {HOW}", ref)
    sys.exit(0)


if __name__ == "__main__":
    main()
