#!/usr/bin/env python3
"""Architecture fitness: the shape rules a compiler will not enforce.

Run: python3 scripts/arch-check.py

Checks (planning/HARNESS.md, "Architecture-fitness"):

  1. The inner layers stay pure. `Network` (the rail data and router) imports
     Foundation only: no UI (UIKit, SwiftUI, WidgetKit, ActivityKit), no
     location (CoreLocation), no Apple `Network` framework and no `URLSession`.
     The app is fully on-device, and the router must run the same in a test,
     the app and the widget. `Engine` (feature 02) is held per target to the
     02 PRD's D1 layout: `TripEngine` imports Foundation + `RailNetwork`,
     `TripReplay` adds `TripEngine`, the `replay` entry point imports only
     `TripReplay` — no sensors, no UI, no `URLSession`; an Engine target the
     check does not know is refused until it is listed. `TripEngine` also
     never reads the clock or randomness (D2): every time comes from an
     input, so a replay gives the same events byte for byte. The App depends
     on these layers, never the reverse, which the import rules make true by
     construction. `AppCore` (feature 03) imports Foundation, Observation and
     `RailNetwork` only — no UI, no sensors, never `TripEngine`.
  2. Every Swift source file opens with a plain-language `///` header — the
     owner reads the code, and a file that cannot introduce itself is not
     finished. `Package.swift` is the one exception to "line 1": its first
     line must be the `// swift-tools-version:` marker, so its header starts
     on line 2.

Exit 0 when clean, 1 with every violation listed. Nothing to check before the
Swift scaffold exists.
"""
import os
import re
import sys

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))

UI_FRAMEWORKS = {"UIKit", "SwiftUI", "WidgetKit", "ActivityKit"}
# Layer root -> allowed imports. Engine is listed per target (02 PRD, D1).
LAYERS = {
    "Network/Sources": {"Foundation"},
    "Engine/Sources/TripEngine": {"Foundation", "RailNetwork"},
    "Engine/Sources/TripReplay": {"Foundation", "RailNetwork", "TripEngine"},
    "Engine/Sources/replay": {"Foundation", "TripReplay"},
    # 03 PRD D1: screen logic, store and permission model, tested headless.
    # Never TripEngine — a guard for building 02 and 03 in parallel (04 may revise).
    "AppCore/Sources/AppCore": {"Foundation", "Observation", "RailNetwork"},
}
# A Swift file under this root outside every listed target is refused.
LISTED_ROOTS = ("Engine/Sources", "AppCore/Sources")
NO_NETWORK = (re.compile(r"\bURLSession\b"), "uses URLSession — the app makes no network calls")
# Layer root -> [(pattern, why)], matched in code with comments stripped.
BANNED_TOKENS = {
    "Network/Sources": [NO_NETWORK],
    "Engine/Sources": [NO_NETWORK],
    "AppCore/Sources": [NO_NETWORK],
    "Engine/Sources/TripEngine": [
        (re.compile(r"\bDate\(\s*\)|\bDate\.now\b|\b(?:Continuous|Suspending)Clock\b"
                    r"|\bCFAbsoluteTimeGetCurrent\b|\bDispatchTime\.now\b"),
         "reads the clock — every TripEngine time comes from an input (D2)"),
        (re.compile(r"\.random\(|\bSystemRandomNumberGenerator\b|\barc4random"),
         "uses randomness — TripEngine is deterministic; randomness lives in TripReplay (D2)"),
    ],
}
# Every tree whose Swift files must carry a header.
HEADER_ROOTS = ("Network", "Engine", "AppCore", "App", "LiveActivity", "Intents",
                "test/support", "test/acceptance")
SKIP_DIRS = {".build", ".swiftpm", "Resources", "Fixtures"}
# Horizontal whitespace only: `\s` would run past the end of the line and read
# the next line's first word (`extension`, `struct`) as the imported module.
IMPORT_RE = re.compile(
    r"^[ \t]*(?:@\w+(?:\([^)]*\))?[ \t]+)*import[ \t]+(?:\w+[ \t]+)?(\w+)", re.M)


def swift_files(top):
    for dirpath, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if name.endswith(".swift"):
                yield os.path.join(dirpath, name)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def code_only(text):
    """The text with comments removed, so a header that explains a ban
    ("never reads Date()") is not read as breaking it."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def check_layers(root):
    problems = []
    for base, allowed in LAYERS.items():
        for path in swift_files(os.path.join(root, base)):
            rel = os.path.relpath(path, root)
            for module in IMPORT_RE.findall(read(path)):
                if module not in allowed:
                    problems.append(f"{rel}: imports {module} — {base} may import "
                                    f"{', '.join(sorted(allowed))}")
    for base in LISTED_ROOTS:
        targets = [b + "/" for b in LAYERS if b.startswith(base + "/")]
        for path in swift_files(os.path.join(root, base)):
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if not rel.startswith(tuple(targets)):
                problems.append(f"{rel}: not in a known {base} target — list it in "
                                "arch-check.py LAYERS with its allowed imports")
    for base, rules in BANNED_TOKENS.items():
        for path in swift_files(os.path.join(root, base)):
            text = code_only(read(path))
            for pattern, why in rules:
                if pattern.search(text):
                    problems.append(f"{os.path.relpath(path, root)}: {why}")
    return problems


def has_header(text, first_line):
    lines = text.splitlines()
    return len(lines) > first_line and lines[first_line].startswith("///")


def check_headers(root):
    problems = []
    package = os.path.join(root, "Package.swift")
    if os.path.isfile(package):
        text = read(package)
        if not text.startswith("// swift-tools-version"):
            problems.append("Package.swift: line 1 must be the // swift-tools-version: marker")
        elif not has_header(text, 1):
            problems.append("Package.swift: line 2 must open a /// plain-language header")
    for base in HEADER_ROOTS:
        for path in swift_files(os.path.join(root, base)):
            if not has_header(read(path), 0):
                problems.append(f"{os.path.relpath(path, root)}: line 1 must open a "
                                "/// plain-language header")
    return problems


def main():
    if not os.path.isfile(os.path.join(ROOT, "Package.swift")):
        print("ARCH: no Swift scaffold yet — nothing to check")
        return 0
    problems = check_layers(ROOT) + check_headers(ROOT)
    if problems:
        print("ARCH: RED\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    print("ARCH: green — layers pure, every file introduces itself")
    return 0


if __name__ == "__main__":
    sys.exit(main())
