#!/usr/bin/env python3
"""Coverage gate: the code that decides whether someone wakes up is tested hardest.

Run: python3 scripts/coverage-gate.py [--report <llvm-cov.json>]

Reads the llvm-cov JSON export `swift test --enable-code-coverage` writes (its
path comes from `swift test --show-codecov-path` unless --report is given;
re-exported across every test bundle, see merged_report) and
holds every app source file to its tier (planning/HARNESS.md, "Coverage"):

  * SAFETY tier, >= 90 % lines — routing, transfers, the long-way-round leg,
    search, "you're here", the trip summary, the permissions banner, the
    Start-trip gate, the trip's starting station (OriginModel, HomeModel),
    and every file of the
    TripEngine target: they decide which stop rings.
  * every other file under the scoped source trees, >= 70 % lines.

A file holding only declarations (types, stored properties, enum cases) has no
executable lines, so llvm-cov omits it; it passes as "nothing to cover". An
executable target's one-call `main.swift` never appears in `swift test`'s
report either (EXEMPT_FILES); it holds no logic, so it is named and skipped.

Scope is the app's own sources only (SOURCE_ROOTS) — never tests, never
dependencies, never generated resource accessors. A source file that the report
does not mention fails the gate: "no data" is not "covered", and a file left
out of the build would otherwise pass by absence.

Exit 0 when every file meets its tier, 1 otherwise, 2 when the report cannot be
read. Before the Swift scaffold exists there is nothing to gate (exit 0).
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))

# The trees whose files are gated. Engine/ joins when feature 02 creates it.
SOURCE_ROOTS = ("Network/Sources", "Engine/Sources", "AppCore/Sources")
SAFETY_FILES = {
    "Router.swift", "Transfer.swift", "AlternateLeg.swift", "Search.swift",
    "ConfidentStation.swift", "LegSummary.swift",
    # 03 PRD D11/D16c: whether a rider can set an alarm at all.
    "MissingPermissionsBanner.swift", "StartTripGate.swift",
    # 03 PRD D13 (E3b Gate 2 NB2): which station a trip starts from.
    "OriginModel.swift", "HomeModel.swift",
}
# Every file of the trip engine decides when someone is woken (02 PRD), so the
# whole TripEngine target is safety tier; its replay tooling is not.
SAFETY_DIRS = ("Engine/Sources/TripEngine/",)
SAFETY_MIN, DEFAULT_MIN = 90.0, 70.0
# Entry points `swift test` cannot cover — each one call into a tested library,
# no logic. Listed by path so a new executable is a deliberate harness change.
EXEMPT_FILES = {
    "Engine/Sources/replay/main.swift": "one call into TripReplay's ReplayCommand",
}


def source_files(root):
    """Every .swift file under the gated trees, as repo-relative paths."""
    found = []
    for base in SOURCE_ROOTS:
        top = os.path.join(root, base)
        for dirpath, _dirs, files in os.walk(top):
            for name in files:
                if name.endswith(".swift"):
                    found.append(os.path.relpath(os.path.join(dirpath, name), root))
    return sorted(found)


# Openers whose `{` holds declarations, not code: type and extension bodies.
DECL_OPENER_RE = re.compile(
    r"^\s*(?:@\w+(?:\([^)]*\))?\s+)*(?:(?:public|internal|fileprivate|private|package|"
    r"final|indirect|nonisolated)\s+)*(?:struct|class|enum|protocol|extension|actor)\b[^{]*\{\s*$")


def declarations_only(path):
    """Whether a Swift file holds no executable code — only type declarations,
    stored properties and enum cases. llvm-cov emits no record for such a
    file (a stored `static let`'s initial value is not instrumented), so
    without this the gate called it "missing" and the only way through was
    to add a computed property for the tool's sake. Any other brace — a
    function, initializer, accessor, closure — counts as code."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r'"(?:\\.|[^"\\])*"', '""', text)
    for line in text.splitlines():
        if "{" in line and not DECL_OPENER_RE.match(line):
            return False
    return True


def report_path(root):
    out = subprocess.run(["swift", "test", "--show-codecov-path"], cwd=root,
                         capture_output=True, text=True, timeout=120)
    path = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ""
    return path if out.returncode == 0 else ""


def merged_report(codecov_json):
    """The llvm-cov export across every test bundle, or None if it cannot be made.

    Xcode 27 runs each test target in its own process, and the JSON `swift test`
    writes then covers only one bundle's binary — the TripEngine sources went
    missing from it entirely. The default.profdata beside it still holds every
    target's counts, so re-export it with each bundle as an object. Falling back
    to the single JSON can only lose files, never pass one without data."""
    codecov = os.path.dirname(codecov_json)
    profdata = os.path.join(codecov, "default.profdata")
    binaries = []
    for bundle in sorted(glob.glob(os.path.join(os.path.dirname(codecov), "*.xctest"))):
        name = os.path.basename(bundle)[:-len(".xctest")]
        binary = os.path.join(bundle, "Contents", "MacOS", name)
        if os.path.isfile(binary):
            binaries.append(binary)
    if not os.path.isfile(profdata) or not binaries:
        return None
    cmd = ["xcrun", "llvm-cov", "export", "-summary-only", "-instr-profile", profdata,
           binaries[0]]
    for binary in binaries[1:]:
        cmd += ["-object", binary]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if out.returncode != 0:
        print(f"COVERAGE: merged export failed ({out.stderr.strip()[:200]}) — "
              "using the single report", file=sys.stderr)
        return None
    try:
        return json.loads(out.stdout)
    except ValueError:
        return None


def line_coverage(report, root):
    """{repo-relative path: (covered, count)} from an llvm-cov JSON export."""
    cov = {}
    for block in report.get("data", []):
        for entry in block.get("files", []):
            name = os.path.realpath(entry.get("filename", ""))
            rel = os.path.relpath(name, os.path.realpath(root))
            lines = entry.get("summary", {}).get("lines", {})
            cov[rel] = (int(lines.get("covered", 0)), int(lines.get("count", 0)))
    return cov


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", help="llvm-cov JSON (default: ask swift test)")
    args = ap.parse_args()

    files = source_files(ROOT)
    if not files:
        print("COVERAGE: no app sources yet — nothing to gate")
        return 0
    path = args.report or report_path(ROOT)
    report = None if args.report or not path else merged_report(path)
    if report is None:
        try:
            with open(path, encoding="utf-8") as f:
                report = json.load(f)
        except (OSError, ValueError) as e:
            print(f"COVERAGE: cannot read the coverage report ({path or 'none'}: "
                  f"{type(e).__name__}) — run `swift test --enable-code-coverage` first",
                  file=sys.stderr)
            return 2

    cov = line_coverage(report, ROOT)
    failures = []
    for rel in files:
        reason = EXEMPT_FILES.get(rel.replace(os.sep, "/"))
        if reason:
            print(f"  ok  exempt entry point ({reason}) {rel}")
            continue
        safety = (os.path.basename(rel) in SAFETY_FILES
                  or rel.replace(os.sep, "/").startswith(SAFETY_DIRS))
        tier = SAFETY_MIN if safety else DEFAULT_MIN
        if rel not in cov:
            if declarations_only(os.path.join(ROOT, rel)):
                print(f"  ok  declarations only (no code to cover) {rel}")
                continue
            failures.append(f"{rel}: not in the coverage report (needs >= {tier:.0f} %)")
            continue
        covered, count = cov[rel]
        pct = 100.0 if count == 0 else 100.0 * covered / count
        mark = "ok " if pct >= tier else "LOW"
        print(f"  {mark} {pct:6.1f} % (>= {tier:.0f}) {rel}")
        if pct < tier:
            failures.append(f"{rel}: {pct:.1f} % < {tier:.0f} %")

    if failures:
        print("COVERAGE: RED\n  " + "\n  ".join(failures), file=sys.stderr)
        return 1
    print(f"COVERAGE: green — {len(files)} file(s) meet their tier")
    return 0


if __name__ == "__main__":
    sys.exit(main())
