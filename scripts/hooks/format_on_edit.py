# STACK ADAPTER — auto-formats a source file on every agent edit. Wired for
# NapStop's Swift toolchain (SwiftFormat). Override via env if needed.
#!/usr/bin/env python3
"""PostToolUse hook on Edit/Write: auto-format a source file the moment an agent
edits it.

Why a hook and not an instruction: the format sensor failed 71 times in the
first week — the single largest red-run class — despite every builder's prompt
already telling it to format. A rule agents must remember costs tokens every
time and still fails; a hook costs nothing and cannot forget. With this in
place no agent ever sees a format-red sensor run for a file it just wrote,
and the "reviewer shipped an unformatted file that blocked another ticket"
failure class is closed at the source.

Advisory by design: PostToolUse runs after the edit landed, so this never
blocks. Every failure mode (no formatter on PATH, file vanished, malformed
input) falls through silently — a formatting convenience must not brick an edit.
"""
import json
import os
import shutil
import subprocess
import sys

# STACK: the one place to wire your formatter. Extensions that trigger it,
# and the command (first element found on PATH; file path appended).
FORMAT_EXTENSIONS = tuple(
    os.environ.get("HARNESS_FORMAT_EXTENSIONS", ".swift").split(","))
FORMATTER = os.environ.get("HARNESS_FORMATTER", "swiftformat").split()


def main():
    data = json.loads(sys.stdin.read())
    path = ((data.get("tool_input") or {}).get("file_path") or "")
    if not path.endswith(FORMAT_EXTENSIONS):
        return
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    if not os.path.isabs(path):
        path = os.path.join(root, path)
    if not os.path.isfile(path):
        return
    fmt = shutil.which(FORMATTER[0])
    if not fmt:
        return
    subprocess.run([fmt, *FORMATTER[1:], path], cwd=root,
                   capture_output=True, timeout=30)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
