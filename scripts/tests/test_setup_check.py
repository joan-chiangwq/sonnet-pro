#!/usr/bin/env python3
"""Fixtures for scripts/setup-check.py — the fill-in-the-blanks gate.

Property under test: essential blanks (HARNESS.md, sensors.sh, CLAUDE.md)
fail the check and are named with line numbers; advisory blanks are listed
but do not fail it; a filled tree passes clean.
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "setup-check.py")

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


def run_tree(files):
    with tempfile.TemporaryDirectory() as tmp:
        for rel, content in files.items():
            full = os.path.join(tmp, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as fh:
                fh.write(content)
        p = subprocess.run(
            [sys.executable, SCRIPT],
            env=dict(os.environ, CLAUDE_PROJECT_DIR=tmp),
            capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr


print("setup-check fixtures\n")

code, out = run_tree({
    "planning/HARNESS.md": "[APP_NAME] is [one paragraph: describe it].",
    "CLAUDE.md": "# CLAUDE.md — MyApp\nAll filled in.",
})
check("an essential blank fails the check", code == 1, out)
check("it names the file", "planning/HARNESS.md" in out, out)
check("with the offending line", "line 1" in out, out)

code, out = run_tree({
    "planning/HARNESS.md": "MyApp is a note-taking app in Rust.",
    "CLAUDE.md": "# CLAUDE.md — MyApp",
    ".claude/agents/builder.md": "You build [YOUR STACK] screens.",
})
check("agent placeholders alone are advisory, not fatal", code == 0, out)

code, out = run_tree({
    "scripts/sensors.sh": 'echo "STACK TODO: wire your analyzer here"',
})
check("a STACK TODO in sensors.sh is essential", code == 1, out)

code, out = run_tree({
    "planning/HARNESS.md": "MyApp is a note-taking app in Rust.",
    "CLAUDE.md": "# CLAUDE.md — MyApp",
    "scripts/sensors.sh": "run cargo clippy\nrun cargo test",
    "planning/tests/E1.md": "| E1-1 | [E1](link) markdown link is fine |",
})
check("a filled tree passes clean", code == 0, out)
check("markdown links are not mistaken for placeholders",
      "planning/tests/E1.md" not in out, out)

code, out = run_tree({
    "scripts/verify.py": "# STACK ADAPTER — rewrite for your stack\nprint(1)",
    "planning/HARNESS.md": "MyApp is filled in.",
})
check("a labeled stack adapter is listed as advisory",
      code == 0 and "scripts/verify.py" in out, out)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all setup-check fixtures pass")
