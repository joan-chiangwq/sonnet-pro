#!/usr/bin/env bash
# Single entry point for every computational sensor (planning/HARNESS.md).
# Exit 0 = all green. The engineer, qa-engineer, and
# advance-status.py's evidence checks all call this — never ad-hoc commands.
# Every run is logged to planning/.state/pipeline.log (green|red|vacuous).
#
# TEMPLATE: the harness machinery here (logging, green-cache, --quick, the
# nested-run guard, fixtures-first ordering) is stack-agnostic and reusable
# as-is. The blocks marked "STACK:" carry placeholder commands — your
# foundation epic's CI ticket replaces them with your real analyzer,
# formatter, test runner, coverage gate and architecture checker.
set -uo pipefail
cd "${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"

# NapStop is a Swift Package Manager workspace (Engine/, Network/ packages +
# the App target). Package.swift at the root proves the scaffold is stood up;
# until the foundation epic creates it, this script is vacuously green.
SCAFFOLD_MARKER="${HARNESS_SCAFFOLD_MARKER:-Package.swift}"

log() {
  d="$PWD/planning/.state"
  mkdir -p "$d"
  printf '%s|sensors|run|%s|%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" "${2:-}" \
    >> "$d/pipeline.log" 2>/dev/null || true
}

# --quick: the static half only — analyze, format, the architecture checker and
# the harness fixtures. Skips the suite and the coverage gate.
#
# This is an *iteration* mode, for a builder mid-ticket who wants the fast
# structural signal without a minute of waiting. It is deliberately NOT what any
# status transition accepts: `advance-status.py` runs the full sensors for
# ticket -> built, because that gate is the builder's proof of work and scoping
# it down would trade a real property for a speculative saving. Use --quick while
# working; the gate still asks for everything.
QUICK=0
NOCACHE=0
for a in "$@"; do
  [ "$a" = "--quick" ] && QUICK=1
  [ "$a" = "--no-cache" ] && NOCACHE=1
done

# --- Green-result cache -----------------------------------------------------
# Sensor runs cluster seconds apart on an identical tree — each one a full
# analyze+format+suite+coverage pass. A green verdict on an unchanged tree
# within the last 10 minutes is the same verdict; re-deriving it buys no
# property, only minutes. The key covers HEAD, staged and unstaged content,
# and untracked files (name/mtime/size), so ANY change misses the cache and
# runs everything. Only a full run (not --quick, not nested) may write or hit
# the cache: the evidence gate in advance-status.py must never accept a scoped
# run's verdict, cached or not. `--no-cache` forces a fresh run. Cache hits
# are logged as green with a 'cached' note, so the pipeline log stays honest
# about what actually ran.
CACHE_FILE="$PWD/planning/.state/sensors-green-cache"
CACHE_TTL=600
tree_key() {
  {
    git rev-parse HEAD 2>/dev/null
    git status --porcelain 2>/dev/null
    git diff HEAD 2>/dev/null
    git ls-files --others --exclude-standard 2>/dev/null \
      | while IFS= read -r f; do stat -f '%N %m %z' "$f" 2>/dev/null; done
  } | shasum -a 256 | cut -d' ' -f1
}
if [ "$QUICK" = "0" ] && [ "${HARNESS_SENSORS_NESTED:-0}" != "1" ] \
   && [ "$NOCACHE" = "0" ] && [ -f "$CACHE_FILE" ]; then
  read -r cached_key cached_ts < "$CACHE_FILE" || true
  now_ts=$(date +%s)
  if [ -n "${cached_key:-}" ] && [ -n "${cached_ts:-}" ] \
     && [ $((now_ts - cached_ts)) -lt "$CACHE_TTL" ] \
     && [ "$(tree_key)" = "$cached_key" ]; then
    age=$((now_ts - cached_ts))
    echo "SENSORS: ALL GREEN (cached — tree unchanged since green run ${age}s ago; --no-cache to force)"
    log green "cached ${age}s"
    exit 0
  fi
fi
# ---------------------------------------------------------------------------

fail=0
failed=""
run() {
  echo "== $* =="
  if ! "$@"; then
    echo "FAIL: $*"
    failed="$failed $2"
    fail=1
  fi
}

# The harness's own fixtures run first and always — they need no app
# toolchain, and the window before one exists is exactly when the pipeline
# machinery is being changed. A protection hook that silently stopped biting
# would not be caught by any app-side sensor.
# GIT_TRACE2_EVENT=0: a global trace2 listener (git-ai) writes into a
# fixture's throwaway .git after git returns, racing the fixture's cleanup.
for t in scripts/tests/test_*.py; do
  [ -e "$t" ] || break
  GIT_TRACE2_EVENT=0 run python3 "$t"
done

# The data pipeline (feature 01) is Python and exists before any Swift scaffold,
# so its tests and the provenance check run on their own trigger: the files
# existing. pipeline.py check fails the build on any bundled value with no
# recorded source (owner rule, PRD §7.2.1).
PIPELINE_RAN=0
if [ -f Tools/data-pipeline/run_tests.py ] && [ "${HARNESS_SENSORS_NESTED:-0}" != "1" ]; then
  run python3 Tools/data-pipeline/run_tests.py
  PIPELINE_RAN=1
fi
if [ -f Tools/data-pipeline/out/network.json ]; then
  run python3 Tools/data-pipeline/pipeline.py check
fi

if [ ! -f "$SCAFFOLD_MARKER" ]; then
  if [ "$fail" -eq 0 ]; then
    if [ "$PIPELINE_RAN" = "1" ]; then
      echo "SENSORS: GREEN — harness + data-pipeline suites pass (Swift toolchain not stood up yet)"
      log green "pipeline suite + harness fixtures pass; no Swift toolchain yet"
    else
      echo "SENSORS: toolchain not stood up yet (foundation epic pending) — vacuously green"
      log vacuous "no toolchain yet; harness fixtures pass"
    fi
    exit 0
  fi
  echo "SENSORS: RED (harness fixtures failed)"
  log red "harness:${failed}"
  exit 1
fi

# Static checks: the Swift compiler is the analyzer (warnings promoted to
# errors so every ticket gets full type-checking for free), plus the toolchain's
# bundled `swift format` in lint mode (config: .swift-format) as the style and
# zero-diff formatting gate — bundled, so nothing extra to install.
run swift build -Xswiftc -warnings-as-errors
FORMAT_PATHS=""
for p in Package.swift Network Engine AppCore App LiveActivity Intents test/support test/acceptance; do
  [ -e "$p" ] && FORMAT_PATHS="$FORMAT_PATHS $p"
done
# shellcheck disable=SC2086  # word-splitting the path list is the point
run swift format lint --strict --recursive --configuration .swift-format $FORMAT_PATHS

# STACK: the test suite + coverage. Keep the two harness properties this block
# had in its original form:
#   * a `pending`-style exclusion, so acceptance cases wired red at T0 don't
#     stop other tickets reaching built — removing a case's pending tag is how
#     work is declared done;
#   * the nested-run guard: a test that runs this script as a subprocess sets
#     HARNESS_SENSORS_NESTED=1, and the inner run skips the suite and the
#     coverage gate (the outer run owns both — a nested suite runs concurrently
#     in the same tree, and a nested coverage gate reads the previous run's
#     stale report).
if [ "${HARNESS_SENSORS_NESTED:-0}" = "1" ]; then
  echo "== test suite (skipped: the outer run owns the suite) =="
  echo "== coverage gate (skipped: the outer run writes the report) =="
elif [ "$QUICK" = "1" ]; then
  echo "== test suite (skipped: --quick) =="
  echo "== coverage gate (skipped: --quick) =="
else
  # `swift test` builds and runs the whole suite. Acceptance cases wired red at
  # T0 carry the `.pending` trait (test/support/Pending.swift), which disables
  # them unless NAPSTOP_RUN_PENDING=1 — removing it is how a ticket is declared
  # done, so one red acceptance case never blocks every other ticket from
  # reaching `built`. The xunit report is what verify-case-execution.py reads.
  unset NAPSTOP_RUN_PENDING  # the red-run switch never leaks into a gate run
  # Under the machine-wide build lock: two checkouts building at once (parallel
  # features, owner ruling 2026-10-29) pushed the load past 60 and failed the
  # wall-clock speed cases (E2a-34/35) on correct code. Queueing costs minutes;
  # a false red costs a whole retry.
  run bash scripts/build-lock.sh swift test --enable-code-coverage --xunit-output .build/test-results.xml
  # Coverage gate: highest on the safety-critical logic (Engine/Router/Search —
  # the code that decides whether someone wakes up). scripts/coverage-gate.py
  # (foundation epic) reads the .xcresult and enforces the HARNESS.md thresholds.
  run python3 scripts/coverage-gate.py
fi

# Structural checks — the rules about the shape of the codebase (see
# planning/HARNESS.md "Architecture-fitness"): Engine/ and Network/ import no
# UIKit/SwiftUI; App depends on them, never the reverse; one write path; every
# file opens with a plain-language header. scripts/arch-check.py (foundation
# epic) enforces these from the package manifests and import graph.
run python3 scripts/arch-check.py

# The end-to-end/integration suite is deliberately NOT run here. It needs a
# real environment, takes minutes and is occasionally flaky; qa-engineer runs
# it at each feature boundary. Keeping it out is what makes this per-ticket
# gate fast and environment-free (planning/HARNESS.md, "Behaviour").

if [ "$fail" -eq 0 ]; then
  echo "SENSORS: ALL GREEN"
  log green
  # Only a full run's verdict is worth remembering (see cache block above).
  if [ "$QUICK" = "0" ] && [ "${HARNESS_SENSORS_NESTED:-0}" != "1" ]; then
    printf '%s %s\n' "$(tree_key)" "$(date +%s)" > "$CACHE_FILE" 2>/dev/null || true
  fi
else
  echo "SENSORS: RED"
  log red "failed:${failed}"
fi
exit "$fail"
