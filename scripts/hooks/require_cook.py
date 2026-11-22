#!/usr/bin/env python3
"""PreToolUse hook on Edit|Write|NotebookEdit|Bash: no code is written or
committed until the agent doing it has loaded the coding standards via the
`cook` skill (owner ruling, 2026-10-23: "any activity related to code invokes
cook for code standards and quality beforehand").

Why a hook and not just a line in each agent file: the rule already existed as
prose for the engineer and was still the kind of step that gets skipped on a
"small" fix. The standards are only worth having if every writer of code saw
them first, so the check is mechanical.

What counts as proof: a `Skill` tool call naming `cook` (or a `/cook` command)
in the transcript of the agent making the change. Subagents are checked against
their own transcript, never the conductor's — one agent loading the standards
does not license another.

What is checked:
- Edit / Write / NotebookEdit of a code file inside the project.
- `git commit` via Bash when the staged set holds a code file — the backstop for
  code written through the shell (heredocs, sed) that skips the editor tools.
Everything else passes untouched. Non-code files (docs, PRDs, data, boards)
never need cook.

Failure policy (fail closed, per the security standard): once the target is
known to be code, any error reading the transcript denies — the guard must not
open on a bug. Errors before that point (unparseable input) allow, so a hook
defect cannot brick editing of documents.
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys

# Source-code extensions across the stacks this repo can hold: the Swift app,
# the Python data pipeline and harness, shell scripts, and CI config.
CODE_EXTS = {
    ".swift", ".m", ".mm", ".h", ".c", ".cc", ".cpp",
    ".py", ".sh", ".bash", ".zsh",
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".kt", ".java", ".dart", ".go", ".rs", ".rb",
    ".sql", ".ipynb",
}
CI_DIR_RE = re.compile(r"(^|/)\.github/workflows/[^/]+\.ya?ml$")
COMMIT_RE = re.compile(r"\bgit\s+(-C\s+\S+\s+)?commit\b")


def project_root():
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def plog(event, ref, note=""):
    """Append to the pipeline audit log; never allowed to fail the hook."""
    try:
        d = os.path.join(project_root(), "planning", ".state")
        os.makedirs(d, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(d, "pipeline.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts}|hook|{event}|{ref}|{' '.join(str(note).split())}\n")
    except Exception:
        pass


def deny(msg, ref):
    plog("deny", ref, msg[:80])
    print(f"CODE STANDARDS: {msg}", file=sys.stderr)
    sys.exit(2)


def is_code(path):
    """True for a source file inside the project; files elsewhere are not ours."""
    root = os.path.realpath(project_root())
    full = path if os.path.isabs(path) else os.path.join(root, path)
    full = os.path.realpath(full)
    if not (full == root or full.startswith(root + os.sep)):
        return False
    rel = os.path.relpath(full, root)
    return os.path.splitext(rel)[1].lower() in CODE_EXTS or bool(CI_DIR_RE.search(rel))


def staged_code_files(command):
    """Code files a `git commit` would record: the index, plus tracked edits
    when the commit stages them itself (-a / --all)."""
    root = project_root()
    names = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=root,
                           capture_output=True, text=True, check=True).stdout.split()
    if re.search(r"\s(-a|--all|-[a-zA-Z]*a[a-zA-Z]*)\b", command):
        names += subprocess.run(["git", "diff", "--name-only"], cwd=root,
                                capture_output=True, text=True, check=True).stdout.split()
    return [n for n in names if is_code(n)]


def agent_transcript(hook_input):
    """The transcript of whoever is making this call.

    The main session's transcript is `<dir>/<session>.jsonl`; a subagent's is
    `<dir>/<session>/subagents/agent-<id>.jsonl`. A subagent call must find its
    own file — falling back to the conductor's would let the conductor's cook
    load count for an agent that never read the standards.
    """
    tp = hook_input.get("transcript_path") or ""
    agent_id = hook_input.get("agent_id") or hook_input.get("agentId")
    if not agent_id:
        return tp
    session_dir = tp[:-len(".jsonl")] if tp.endswith(".jsonl") else tp
    hits = glob.glob(os.path.join(session_dir, "subagents", f"agent-{agent_id}.jsonl"))
    if not hits:
        hits = glob.glob(os.path.join(os.path.dirname(tp), "**", f"agent-{agent_id}.jsonl"),
                         recursive=True)
    if not hits:
        raise FileNotFoundError(f"no transcript found for agent {agent_id}")
    return hits[0]


def cook_loaded(transcript):
    """True once the transcript shows a cook Skill call or a /cook command."""
    with open(transcript, encoding="utf-8") as f:
        for line in f:
            if "cook" not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            content = (entry.get("message") or {}).get("content")
            if isinstance(content, str):
                if "<command-name>/cook</command-name>" in content:
                    return True
                continue
            for block in content or []:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                skill = str((block.get("input") or {}).get("skill", ""))
                if block.get("name") == "Skill" and (skill == "cook" or skill.endswith(":cook")):
                    return True
    return False


HOW = ("invoke the `cook` skill first with a one-line summary of the task "
       "(stack + area, e.g. 'Swift Network package: station search index'), read the "
       "payload it returns, then retry. Owner rule: every code activity loads the "
       "standards beforehand (WORKFLOW.md).")


def main():
    try:
        hook_input = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        sys.exit(0)
    tool = hook_input.get("tool_name") or ""
    ti = hook_input.get("tool_input") or {}

    # Step 1 — decide whether this call touches code at all.
    if tool in ("Edit", "Write", "NotebookEdit"):
        target = ti.get("file_path") or ti.get("notebook_path") or ""
        if not target or not is_code(target):
            sys.exit(0)
        ref = os.path.relpath(os.path.realpath(target) if os.path.isabs(target) else target,
                              os.path.realpath(project_root()))
    elif tool == "Bash":
        command = ti.get("command") or ""
        if not COMMIT_RE.search(command):
            sys.exit(0)
        try:
            files = staged_code_files(command)
        except Exception as exc:
            deny(f"could not list the files this commit records ({exc}); "
                 "cannot confirm the coding standards were loaded.", "commit")
        if not files:
            sys.exit(0)
        ref = "commit:" + ",".join(files[:3])
    else:
        sys.exit(0)

    # Step 2 — code is involved: require proof of cook, failing closed.
    try:
        ok = cook_loaded(agent_transcript(hook_input))
    except Exception as exc:
        deny(f"could not verify that the coding standards were loaded ({exc}). "
             f"To proceed, {HOW}", ref)
    if not ok:
        deny(f"`{ref}` is code and this agent has not loaded the coding standards. "
             f"To proceed, {HOW}", ref)
    sys.exit(0)


if __name__ == "__main__":
    main()
