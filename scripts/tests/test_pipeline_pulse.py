#!/usr/bin/env python3
"""The stall sensor must see every dispatch, not only the hook's.

A SendMessage resume is logged by the conductor as `|<agent>|dispatch|`
(HARNESS.md "Pipeline pulse"). The sensor once matched `|hook|dispatch|` only,
so every resumed agent looked like a dropped baton and the alarm cried wolf.
"""
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PULSE = os.path.join(os.path.dirname(HERE), "pipeline-pulse.py")
failures = 0


def check(name, ok, detail=""):
    global failures
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures += 1
        print(f"        {detail[:300]}")


def run(lines):
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, "planning", ".state")
        os.makedirs(d)
        with open(os.path.join(d, "pipeline.log"), "w") as f:
            f.write("\n".join(lines) + "\n")
        p = subprocess.run([sys.executable, PULSE, "check"], cwd=tmp, capture_output=True,
                           text=True, env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp))
        return p.returncode, p.stdout + p.stderr


old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
later = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1800))
handoff = f"{old}|pm|report|02-trip-engine|prd drafted"

print("pipeline-pulse fixtures\n")
code, out = run([handoff])
check("a handoff with no later dispatch is flagged", "undispatched handoff" in out, out)
code, out = run([handoff, f"{later}|hook|dispatch|02-trip-engine|engineer model=default"])
check("a hook dispatch clears it", "undispatched handoff" not in out, out)
code, out = run([handoff, f"{later}|product-manager|dispatch|02-trip-engine|resumed"])
check("a conductor-logged resume clears it", "undispatched handoff" not in out, out)
code, out = run([handoff, f"{later}|orchestrator|note|02-trip-engine|mentions |dispatch| in text"])
check("the word dispatch inside a note does not count", "undispatched handoff" in out, out)

if failures:
    sys.exit(f"{failures} pipeline-pulse fixture(s) failed")
print("all pipeline-pulse fixtures pass")
