#!/usr/bin/env python3
"""Fixtures for the code-standards hook: code waits for `cook`, nothing else does.

Run: python3 scripts/tests/test_require_cook.py

Both directions matter. Too loose and an agent writes Swift without ever having
read the standards — the owner's rule becomes decoration. Too strict and a PRD
or board edit is refused for a skill that has nothing to say about prose, and
agents learn to route around the hook. Each case runs the real hook against a
throwaway project + transcript, so the pipeline log is never touched.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(os.path.dirname(HERE), "hooks", "require_cook.py")
DENY, ALLOW = "deny", "allow"

COOK_CALL = {"message": {"role": "assistant", "content": [
    {"type": "tool_use", "name": "Skill", "input": {"skill": "cook", "args": "Swift"}}]}}
OTHER_SKILL = {"message": {"role": "assistant", "content": [
    {"type": "tool_use", "name": "Skill", "input": {"skill": "kermit"}}]}}
COOK_COMMAND = {"message": {"role": "user",
                            "content": "<command-name>/cook</command-name> audit"}}
# Prose that merely mentions cook is not a load of the standards.
COOK_MENTION = {"message": {"role": "user", "content": "remember to invoke cook later"}}


def write_jsonl(path, entries):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


def run(project, transcript, tool, tool_input, agent_id=None):
    payload = {"tool_name": tool, "tool_input": tool_input, "transcript_path": transcript}
    if agent_id:
        payload["agent_id"] = agent_id
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                       capture_output=True, text=True,
                       env=dict(os.environ, CLAUDE_PROJECT_DIR=project))
    return DENY if p.returncode == 2 else ALLOW


def git(project, *args):
    subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)


def main():
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        project = os.path.join(tmp, "repo")
        os.makedirs(project)
        git(project, "init", "-q")
        tdir = os.path.join(tmp, "transcripts")
        main_with = os.path.join(tdir, "s1.jsonl")
        main_without = os.path.join(tdir, "s2.jsonl")
        main_mention = os.path.join(tdir, "s3.jsonl")
        main_command = os.path.join(tdir, "s4.jsonl")
        write_jsonl(main_with, [OTHER_SKILL, COOK_CALL])
        write_jsonl(main_without, [OTHER_SKILL])
        write_jsonl(main_mention, [COOK_MENTION])
        write_jsonl(main_command, [COOK_COMMAND])
        # Subagent transcripts live under <session>/subagents/agent-<id>.jsonl.
        write_jsonl(os.path.join(tdir, "s1", "subagents", "agent-eng.jsonl"), [OTHER_SKILL])
        write_jsonl(os.path.join(tdir, "s2", "subagents", "agent-rev.jsonl"), [COOK_CALL])

        swift = os.path.join(project, "App", "Home.swift")
        cases = [
            # --- code edits need cook in the writer's own transcript ---
            (DENY, "Swift edit, no cook loaded", main_without, "Edit",
             {"file_path": swift}, None),
            (ALLOW, "Swift edit after a cook Skill call", main_with, "Edit",
             {"file_path": swift}, None),
            (ALLOW, "Python write after a /cook command", main_command, "Write",
             {"file_path": os.path.join(project, "Tools", "fetch.py")}, None),
            (DENY, "prose mentioning cook is not a load", main_mention, "Write",
             {"file_path": os.path.join(project, "scripts", "x.sh")}, None),
            (DENY, "CI workflow counts as code", main_without, "Write",
             {"file_path": os.path.join(project, ".github", "workflows", "ci.yml")}, None),
            (DENY, "relative code path resolves into the project", main_without, "Edit",
             {"file_path": "Engine/Trip.swift"}, None),
            # --- subagents are judged on their own transcript only ---
            (DENY, "subagent without cook, though the conductor loaded it", main_with,
             "Edit", {"file_path": swift}, "eng"),
            (ALLOW, "subagent that loaded cook itself", main_without, "Edit",
             {"file_path": swift}, "rev"),
            # Claude Code may hand a subagent its own transcript path directly.
            (ALLOW, "subagent given its own transcript path",
             os.path.join(tdir, "s2", "subagents", "agent-rev.jsonl"), "Edit",
             {"file_path": swift}, "rev"),
            (DENY, "subagent transcript missing fails closed", main_with, "Edit",
             {"file_path": swift}, "ghost"),
            (DENY, "unreadable main transcript fails closed", os.path.join(tdir, "nope.jsonl"),
             "Edit", {"file_path": swift}, None),
            # --- everything that isn't code passes untouched ---
            (ALLOW, "PRD edit needs no cook", main_without, "Edit",
             {"file_path": os.path.join(project, "planning", "prds", "01.md")}, None),
            (ALLOW, "bundled data is not code", main_without, "Write",
             {"file_path": os.path.join(project, "App", "network.json")}, None),
            (ALLOW, "non-workflow YAML is not code", main_without, "Write",
             {"file_path": os.path.join(project, "config", "x.yml")}, None),
            (ALLOW, "files outside the project are not ours", main_without, "Write",
             {"file_path": os.path.join(tmp, "scratch", "probe.py")}, None),
            (ALLOW, "non-commit Bash is ignored", main_without, "Bash",
             {"command": "swift test"}, None),
            (ALLOW, "commit with nothing staged", main_without, "Bash",
             {"command": "git commit -m 'docs'"}, None),
        ]
        for want, name, transcript, tool, ti, agent in cases:
            got = run(project, transcript, tool, ti, agent)
            ok = got == want
            failures += not ok
            print(f"  {'PASS' if ok else 'FAIL'}  {name}: expected {want}, got {got}")

        # --- the commit backstop: code written via the shell is still caught ---
        with open(os.path.join(project, "notes.md"), "w") as f:
            f.write("prose\n")
        git(project, "add", "notes.md")
        commit_cases = [(ALLOW, "commit of docs only", main_without)]
        for want, name, transcript in commit_cases:
            got = run(project, transcript, "Bash", {"command": "git commit -m 'x'"})
            failures += got != want
            print(f"  {'PASS' if got == want else 'FAIL'}  {name}: expected {want}, got {got}")
        os.makedirs(os.path.join(project, "Engine"))
        with open(os.path.join(project, "Engine", "Trip.swift"), "w") as f:
            f.write("struct Trip {}\n")
        git(project, "add", "Engine/Trip.swift")
        for want, name, transcript in [
            (DENY, "commit staging Swift without cook", main_without),
            (ALLOW, "commit staging Swift after cook", main_with),
        ]:
            got = run(project, transcript, "Bash", {"command": "git commit -m 'feat'"})
            failures += got != want
            print(f"  {'PASS' if got == want else 'FAIL'}  {name}: expected {want}, got {got}")

    print("\nall require_cook fixtures pass" if not failures
          else f"\n{failures} require_cook fixture(s) FAILED")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
