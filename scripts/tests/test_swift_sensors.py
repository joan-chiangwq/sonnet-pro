#!/usr/bin/env python3
"""Fixtures for the Swift sensors: coverage gate, architecture check, xunit reader.

Each tool is a gate an epic cannot pass without, so each is pinned both ways —
it passes the shape it should, and it refuses the shape it exists to catch.
Pure file fixtures: no Swift toolchain needed, so these run on any laptop.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:400]}")


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def run(script, root, *args):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args],
                       cwd=root, capture_output=True, text=True, env=env, timeout=60)
    return p.returncode, p.stdout + p.stderr


def cov_report(root, entries):
    data = {"data": [{"files": [
        {"filename": os.path.join(root, rel),
         "summary": {"lines": {"covered": covered, "count": count}}}
        for rel, covered, count in entries]}]}
    return write(root, "cov.json", json.dumps(data))


HEADER = "/// A fixture file.\nimport Foundation\n"
CODE = HEADER + "func f() -> Int { 1 }\n"  # executable, so it must be in the report
PACKAGE = "// swift-tools-version: 6.2\n/// The fixture package.\nimport PackageDescription\n"

print("swift-sensor fixtures\n")

# --- coverage gate ---------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Network/Sources/RailNetwork/Router.swift", CODE)
    write(tmp, "Network/Sources/RailNetwork/Model.swift", CODE)
    report = cov_report(tmp, [("Network/Sources/RailNetwork/Router.swift", 92, 100),
                              ("Network/Sources/RailNetwork/Model.swift", 71, 100)])
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: files at their tier pass", code == 0, out)

    report = cov_report(tmp, [("Network/Sources/RailNetwork/Router.swift", 85, 100),
                              ("Network/Sources/RailNetwork/Model.swift", 85, 100)])
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: a safety file under 90 % is refused even when others are fine",
          code == 1 and "Router.swift" in out, out)

    report = cov_report(tmp, [("Network/Sources/RailNetwork/Router.swift", 95, 100)])
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: a source file missing from the report is refused",
          code == 1 and "Model.swift" in out and "not in the coverage report" in out, out)

# A declarations-only file has no instrumented lines, so llvm-cov omits it.
# It passes as "nothing to cover" — but one function makes it code again.
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Network/Sources/RailNetwork/Router.swift", HEADER)
    write(tmp, "Network/Sources/RailNetwork/Ids.swift",
          "/// Ids.\nimport Foundation\n\npublic struct StationID: Hashable {\n"
          "    public let raw: String  // a { in a comment is not code\n"
          "    static let none = StationID(raw: \"{\")\n}\n\npublic enum Shape {\n    case line, loop\n}\n")
    report = cov_report(tmp, [("Network/Sources/RailNetwork/Router.swift", 95, 100)])
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: a declarations-only file absent from the report passes",
          code == 0 and "declarations only" in out, out)
    write(tmp, "Network/Sources/RailNetwork/Ids.swift",
          "/// Ids.\npublic struct StationID {\n    func f() -> Int { 1 }\n}\n")
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: a file with a function absent from the report still fails",
          code == 1 and "Ids.swift" in out, out)

# Feature 02: every TripEngine file is safety tier; TripReplay is not.
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Engine/Sources/TripEngine/Fusion.swift", CODE)
    write(tmp, "Engine/Sources/TripReplay/Replay.swift", CODE)
    report = cov_report(tmp, [("Engine/Sources/TripEngine/Fusion.swift", 85, 100),
                              ("Engine/Sources/TripReplay/Replay.swift", 75, 100)])
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: any TripEngine file under 90 % is refused; TripReplay at 75 % passes",
          code == 1 and "Fusion.swift: 85.0 % < 90 %" in out and "Replay.swift:" not in out.split("RED")[-1], out)

# N1: the replay entry point never reaches `swift test`'s report; only that
# named file is skipped — any other main.swift missing from it still fails.
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Engine/Sources/replay/main.swift", CODE)
    write(tmp, "Engine/Sources/TripReplay/Replay.swift", CODE)
    report = cov_report(tmp, [("Engine/Sources/TripReplay/Replay.swift", 80, 100)])
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: the replay entry point absent from the report is exempt",
          code == 0 and "exempt entry point" in out, out)
    write(tmp, "Engine/Sources/other/main.swift", CODE)
    code, out = run("coverage-gate.py", tmp, "--report", report)
    check("coverage: an unlisted main.swift absent from the report still fails",
          code == 1 and "other/main.swift" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    code, out = run("coverage-gate.py", tmp, "--report", "nowhere.json")
    check("coverage: no app sources yet is not a failure", code == 0, out)

# --- architecture check ----------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Package.swift", PACKAGE)
    write(tmp, "Network/Sources/RailNetwork/Router.swift", HEADER)
    write(tmp, "test/support/Pending.swift", "/// The pending trait.\nimport Testing\n")
    code, out = run("arch-check.py", tmp)
    check("arch: a pure layer with headers passes (Package.swift header on line 2)",
          code == 0, out)

    write(tmp, "Network/Sources/RailNetwork/Bad.swift", "/// Bad.\nimport SwiftUI\n")
    write(tmp, "Network/Sources/RailNetwork/Net.swift",
          "/// Net.\nimport Foundation\nlet s = URLSession.shared\n")
    write(tmp, "Network/Sources/RailNetwork/Loc.swift", "/// Loc.\n@preconcurrency import CoreLocation\n")
    write(tmp, "test/acceptance/E9/NoHeader.swift", "import Testing\n")
    code, out = run("arch-check.py", tmp)
    check("arch: a UI import in Network is refused", code == 1 and "imports SwiftUI" in out, out)
    check("arch: URLSession in Network is refused", "uses URLSession" in out, out)
    check("arch: an attributed import is still seen", "imports CoreLocation" in out, out)
    check("arch: a file with no /// header is refused", "NoHeader.swift" in out, out)

# The import pattern must stop at the end of its line: `\s` once read the
# next line's first word as the module, so `import UIKit` + blank line +
# `struct …` in Engine looked like importing "struct" and passed.
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Package.swift", PACKAGE)
    write(tmp, "Network/Sources/RailNetwork/Ext.swift",
          "/// Ext.\nimport Foundation\n\nextension String {}\n")
    code, out = run("arch-check.py", tmp)
    check("arch: a blank line after an allowed import is not misread", code == 0, out)
    write(tmp, "Engine/Sources/TripEngine/Bad.swift", "/// Bad.\nimport UIKit\n\nstruct S {}\n")
    code, out = run("arch-check.py", tmp)
    check("arch: a UI import in Engine followed by a blank line is still refused",
          code == 1 and "imports UIKit" in out, out)

# N2/N3: Engine is held per target (02 PRD D1) and TripEngine is
# deterministic (D2) — a comment explaining the ban does not trip it.
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Package.swift", PACKAGE)
    write(tmp, "Engine/Sources/TripEngine/Ok.swift",
          "/// Never reads Date() or .random(in:).\nimport Foundation\nimport RailNetwork\n"
          "let t = Date(timeIntervalSince1970: 0) // not Date.now\n")
    write(tmp, "Engine/Sources/TripReplay/Ok.swift",
          "/// Ok.\nimport Foundation\nimport TripEngine\nlet r = Int.random(in: 0...1)\n")
    write(tmp, "Engine/Sources/replay/main.swift", "/// Entry.\nimport TripReplay\n")
    code, out = run("arch-check.py", tmp)
    check("arch: each Engine target within its imports passes; randomness allowed in TripReplay",
          code == 0, out)
    write(tmp, "Engine/Sources/TripEngine/Loc.swift", "/// Loc.\nimport CoreLocation\n")
    write(tmp, "Engine/Sources/TripEngine/Rep.swift", "/// Rep.\nimport TripReplay\n")
    write(tmp, "Engine/Sources/replay/Extra.swift", "/// Extra.\nimport TripEngine\n")
    write(tmp, "Engine/Sources/TripReplay/Net.swift",
          "/// Net.\nimport Foundation\nlet s = URLSession.shared\n")
    write(tmp, "Engine/Sources/TripEngine/Clock.swift",
          "/// Clock.\nimport Foundation\nlet a = Date()\n")
    write(tmp, "Engine/Sources/TripEngine/Now.swift",
          "/// Now.\nimport Foundation\nlet b = Date.now\n")
    write(tmp, "Engine/Sources/TripEngine/Dice.swift",
          "/// Dice.\nimport Foundation\nlet c = Double.random(in: 0..<1)\n")
    write(tmp, "Engine/Sources/Stray/S.swift", "/// Stray.\nimport Foundation\n")
    code, out = run("arch-check.py", tmp)
    check("arch: CoreLocation in TripEngine is refused", code == 1 and "Loc.swift: imports CoreLocation" in out, out)
    check("arch: TripEngine importing TripReplay is refused", "Rep.swift: imports TripReplay" in out, out)
    check("arch: the replay entry point importing TripEngine is refused", "Extra.swift: imports TripEngine" in out, out)
    check("arch: URLSession anywhere under Engine is refused", "Net.swift: uses URLSession" in out, out)
    check("arch: Date() and Date.now in TripEngine are refused",
          "Clock.swift: reads the clock" in out and "Now.swift: reads the clock" in out, out)
    check("arch: randomness in TripEngine is refused", "Dice.swift: uses randomness" in out, out)
    check("arch: an unlisted Engine target is refused", "Stray/S.swift: not in a known" in out, out)
    check("arch: comments never trip the clock or random ban", "Ok.swift" not in out, out)

# 03 PRD D1: AppCore stays headless and never reaches the trip engine.
with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Package.swift", PACKAGE)
    write(tmp, "AppCore/Sources/AppCore/Store.swift",
          "/// Store.\nimport Foundation\nimport Observation\nimport RailNetwork\n")
    code, out = run("arch-check.py", tmp)
    check("arch: AppCore with Foundation, Observation and RailNetwork passes", code == 0, out)
    write(tmp, "AppCore/Sources/AppCore/Eng.swift", "/// Eng.\nimport TripEngine\n")
    write(tmp, "AppCore/Sources/AppCore/UI.swift", "/// UI.\nimport SwiftUI\n")
    write(tmp, "AppCore/Sources/AppCore/Loc.swift", "/// Loc.\nimport CoreLocation\n")
    code, out = run("arch-check.py", tmp)
    check("arch: AppCore importing TripEngine, SwiftUI or CoreLocation is refused",
          code == 1 and "Eng.swift: imports TripEngine" in out
          and "UI.swift: imports SwiftUI" in out and "Loc.swift: imports CoreLocation" in out, out)

with tempfile.TemporaryDirectory() as tmp:
    write(tmp, "Package.swift", "/// Header first.\n// swift-tools-version: 6.2\n")
    code, out = run("arch-check.py", tmp)
    check("arch: Package.swift must keep the tools-version marker on line 1",
          code == 1 and "swift-tools-version" in out, out)

# --- xunit reader (case execution) -----------------------------------------
spec = importlib.util.spec_from_file_location(
    "vce", os.path.join(SCRIPTS, "verify-case-execution.py"))
vce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vce)
XUNIT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites><testsuite name="TestResults">
<testcase classname="X.E9Tests" name="test_E9_01_passes()" time="0.1"/>
<testcase classname="X.E9Tests" name="test_E9_02_pending()" time="0"><skipped>pending</skipped></testcase>
<testcase classname="X.E9Tests" name="test_E9_03_fails()" time="0.1"><failure message="x"/></testcase>
<testcase classname="X.Other" name="test_E8_01_other_epic()" time="0.1"/>
</testsuite></testsuites>"""
got = vce.parse_swift_xunit(XUNIT, "E9")
check("xunit: a passing case is recorded as run", got.get("E9-1", {}).get("result") == "success", got)
check("xunit: a pending case surfaces as skipped", got.get("E9-2", {}).get("skipped") is True, got)
check("xunit: a failing case is recorded as failed", got.get("E9-3", {}).get("result") == "failure", got)
check("xunit: another epic's cases are ignored", "E8-1" not in got and len(got) == 3, got)

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} swift-sensor fixtures pass")
