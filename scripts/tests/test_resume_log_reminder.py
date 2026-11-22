#!/usr/bin/env python3
"""resume_log_reminder.py — a resumed gated agent still gets the LOG_FOOTER.

The failure this pins: once six builder dispatches were resumed
mid-session via SendMessage (not a fresh Agent call) and none of them carried
the mandatory logging instructions. gate_dispatch.py's LOG_FOOTER is injected
only on the Agent tool matcher — SendMessage has no hook of its own — so a
resumed agent, doing the same gated job, silently lost the reminder. The fix
is a registry (planning/.state/agent_registry.json, written by
gate_dispatch.py's allow_gated()) mapping an agent's SendMessage name back to
its subagent_type, plus this hook, which re-attaches LOG_FOOTER whenever the
target resolves to a gated type.

Run: python3 scripts/tests/test_resume_log_reminder.py
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HOOK = os.path.join(REPO, "scripts", "hooks", "resume_log_reminder.py")


def write_registry(tmp, reg):
    path = os.path.join(tmp, "planning", ".state", "agent_registry.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(reg, f)


def run_hook(tmp, to, message):
    payload = {"tool_name": "SendMessage", "tool_input": {"to": to, "message": message}}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    p = subprocess.run(
        [sys.executable, HOOK], input=json.dumps(payload),
        capture_output=True, text=True, env=env, cwd=tmp, timeout=30,
    )
    updated_message = None
    for line in p.stdout.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out = json.loads(line)
                updated_message = (out.get("hookSpecificOutput", {})
                                      .get("updatedInput", {}).get("message"))
            except Exception:
                pass
    return p.returncode, p.stdout + p.stderr, updated_message


results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:400]}")


print("resume-log-reminder fixtures\n")

# 1. THE case: today's actual drift, replayed. A registered builder is
#    resumed by name; the footer must come back.
with tempfile.TemporaryDirectory() as tmp:
    write_registry(tmp, {"E2b-T5 sign-out policy": "engineer"})
    code, out, msg = run_hook(tmp, "E2b-T5 sign-out policy", "keep going")
    check("a resumed registered builder is allowed", code == 0, out)
    check("LOG_FOOTER is re-attached to the message",
          bool(msg) and "LOG (mandatory" in msg, str(msg))
    check("the original message text survives",
          bool(msg) and msg.startswith("keep going"), str(msg))

# 2. Every other gated type is covered too, not just builders.
for sub in ("qa-engineer", "engineer", "adversarial-reviewer", "product-manager"):
    with tempfile.TemporaryDirectory() as tmp:
        write_registry(tmp, {"agent-x": sub})
        code, out, msg = run_hook(tmp, "agent-x", "continue")
        check(f"{sub} resumed by name gets the footer",
              bool(msg) and "LOG (mandatory" in msg, str(msg))

# 3. A name not in the registry (unrelated teammate, "main", a stale id) is
#    left completely untouched — no allow output at all.
with tempfile.TemporaryDirectory() as tmp:
    write_registry(tmp, {"E2b-T5 sign-out policy": "engineer"})
    code, out, msg = run_hook(tmp, "main", "status please")
    check("an unregistered target passes through untouched",
          code == 0 and msg is None, out)

# 4. A name that IS registered but maps to a non-gated agent type (a future
#    registry entry from a general-purpose Agent call, say) is left alone.
with tempfile.TemporaryDirectory() as tmp:
    write_registry(tmp, {"researcher": "general-purpose"})
    code, out, msg = run_hook(tmp, "researcher", "keep digging")
    check("a non-gated registered agent is left alone",
          code == 0 and msg is None, out)

# 5. No registry file at all (fresh repo, nothing dispatched yet) fails open.
with tempfile.TemporaryDirectory() as tmp:
    code, out, msg = run_hook(tmp, "anyone", "hello")
    check("a missing registry fails open", code == 0 and msg is None, out)

# 6. A corrupt registry fails open rather than blocking every resume.
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "planning", ".state", "agent_registry.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("not json{{{")
    code, out, msg = run_hook(tmp, "anyone", "hello")
    check("a corrupt registry fails open", code == 0 and msg is None, out)

# 7. Non-SendMessage tool calls are ignored entirely.
with tempfile.TemporaryDirectory() as tmp:
    write_registry(tmp, {"E2b-T5 sign-out policy": "engineer"})
    payload = {"tool_name": "Agent", "tool_input": {"to": "x", "message": "y"}}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                        capture_output=True, text=True, env=env, cwd=tmp, timeout=30)
    check("a non-SendMessage tool call is a no-op", p.returncode == 0 and not p.stdout.strip())

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} resume-log-reminder fixtures pass")
