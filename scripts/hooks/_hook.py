"""Shared plumbing for the kit's hooks: read the call, know who is calling, deny.

Failure policy: unreadable hook input lets the call through (a hook bug must not
brick the session); once a call is known to touch something guarded, any error
denies (fail closed).
"""
import glob
import re
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import kit  # noqa: E402,F401  (re-exported for the hooks)

MAIN = "main"        # the conducting session
UNKNOWN = "unknown"  # a subagent whose type can't be confirmed — treated as least trusted


def read_input():
    try:
        return json.loads(sys.stdin.read() or "{}")
    except ValueError:
        sys.exit(0)


def identity(hook_input):
    """'main' for the session, the agent type for a subagent, else 'unknown'."""
    agent_id = hook_input.get("agent_id") or hook_input.get("agentId")
    if not agent_id:
        return MAIN
    agent_type = hook_input.get("agent_type") or hook_input.get("agentType")
    if agent_type:
        return agent_type
    tp = hook_input.get("transcript_path") or ""
    session_dir = tp[:-len(".jsonl")] if tp.endswith(".jsonl") else tp
    for meta in glob.glob(os.path.join(session_dir, "subagents", f"agent-{agent_id}.meta.json")):
        try:
            with open(meta, encoding="utf-8") as f:
                return json.load(f).get("agentType") or UNKNOWN
        except (OSError, ValueError):
            return UNKNOWN
    return UNKNOWN


def deny(rule, msg, ref="", who=""):
    kit.log(f"hook:{rule}", "deny", ref, f"{who} {msg[:100]}")
    print(f"{rule.upper()}: {msg}", file=sys.stderr)
    sys.exit(2)


def rel(target):
    """Project-relative path, or None when the target is outside the project."""
    root = os.path.realpath(kit.ROOT)
    full = os.path.realpath(target if os.path.isabs(target) else os.path.join(root, target))
    if full != root and not full.startswith(root + os.sep):
        return None
    return os.path.relpath(full, root)


def classify(path_, cfg):
    """'acceptance', 'harness', 'records', 'code' or 'doc' for a project path."""
    if path_ in (kit.STATE, kit.LOG):
        return "records"
    if path_.startswith(cfg["acceptance_dir"].rstrip("/") + "/"):
        return "acceptance"
    if kit.within(path_, cfg["harness_paths"]):
        return "harness"
    if kit.within(os.path.basename(path_), cfg["config_files"]) or \
            kit.within(path_, cfg["config_files"]) or \
            os.path.splitext(path_)[1].lower() in cfg["code_exts"]:
        return "code"
    return "doc"


def staged(command=""):
    names = kit.git("diff", "--cached", "--name-only").split()
    if " -a" in f" {command}" or "--all" in command:
        names += kit.git("diff", "--name-only").split()
    return [n for n in names if n]


HEREDOC_RE = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?\n.*?\n\s*\1\b", re.S)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
CHAIN_RE = re.compile(r";|&&|\|\||\||`|\$\(")


def bare(command):
    """The command with heredoc bodies and quoted strings blanked — what the
    shell will actually execute, minus message text."""
    return QUOTED_RE.sub("''", HEREDOC_RE.sub("<<EOF", command))


def single_git(command):
    """True for one plain git command (no chaining, no redirection)."""
    b = bare(command).strip()
    return b.startswith("git ") and not CHAIN_RE.search(b) and ">" not in b
