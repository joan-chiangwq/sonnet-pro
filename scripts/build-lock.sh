#!/usr/bin/env bash
# Run a command with exclusive use of the build tree, queueing rather than
# colliding.
#
#   bash scripts/build-lock.sh <your integration-test command>
#   bash scripts/build-lock.sh <your app build command>
#
# Why this exists. Two builds started at once share their build caches,
# the toolchain's shared caches. They do not fail cleanly — one takes a lock
# inside the build tool and the other sits at 0% CPU indefinitely, looking exactly like a
# slow first build. That happened here: a device run and qa-engineer's suite
# were started in parallel, the first build burned five minutes accumulating
# ten seconds of CPU, and "a process exists" was mistaken for "work is
# happening".
#
# The rule this enforces: **one build at a time, machine-wide.** A second caller
# waits for the first rather than corrupting its state. Waiting is slower than
# colliding only in theory; in practice a collision costs a full restart.
#
# Diagnosis, not just prevention: while waiting, this reports who holds the lock
# and how long it has held it, so a genuine hang is visible instead of being
# indistinguishable from a queue.
set -uo pipefail

LOCK_DIR="${HARNESS_BUILD_LOCK:-${TMPDIR:-/tmp}/harness-build.lock}"
# 7 minutes, and the number is chosen against the agent runner, not the build.
# An agent is killed after 600s with no output of its own, and a queued caller
# produces none: this script's heartbeat goes to the terminal, but the agent is
# silent for as long as its single command runs. So waiting 424s and then
# building for 212s is 636s inside one call — over the line, and the agent dies
# holding uncommitted work. Three builders were lost that way in one afternoon.
# Timing out at 420s returns a retryable failure while the agent is
# still alive to act on it, which is strictly better than being killed.
WAIT_TIMEOUT="${HARNESS_BUILD_LOCK_TIMEOUT:-420}"
POLL=3

if [ "$#" -eq 0 ]; then
  echo "usage: bash scripts/build-lock.sh <command> [args...]" >&2
  exit 64
fi

# A lock whose owning process is gone is stale — a build that was killed (or a
# machine that restarted) must not block every future build forever.
release_if_stale() {
  local pid
  pid=$(cat "$LOCK_DIR/pid" 2>/dev/null || echo "")
  if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
    echo "build-lock: clearing a stale lock (owner pid ${pid:-unknown} is gone)" >&2
    rm -f "$LOCK_DIR/pid" "$LOCK_DIR/cmd" "$LOCK_DIR/started" 2>/dev/null
    rmdir "$LOCK_DIR" 2>/dev/null
    return 0
  fi
  return 1
}

# Already inside the lock (sensors.sh run by a caller that holds it, e.g.
# device.sh or an agent's own build-lock call): run straight through. Without
# this, the inner call would queue behind its own parent until it timed out.
if [ "${HARNESS_BUILD_LOCK_HELD:-0}" = "1" ]; then
  exec "$@"
fi

waited=0
# `mkdir` is atomic on every filesystem that matters, which makes it a correct
# mutex without depending on flock (absent on macOS by default).
until mkdir "$LOCK_DIR" 2>/dev/null; do
  if release_if_stale; then continue; fi
  if [ "$waited" -ge "$WAIT_TIMEOUT" ]; then
    echo "build-lock: TIMED OUT after ${waited}s waiting for the build lock." >&2
    echo "  holder pid: $(cat "$LOCK_DIR/pid" 2>/dev/null || echo unknown)" >&2
    echo "  holder cmd: $(cat "$LOCK_DIR/cmd" 2>/dev/null || echo unknown)" >&2
    echo "  held since: $(cat "$LOCK_DIR/started" 2>/dev/null || echo unknown)" >&2
    echo "  If that process is genuinely wedged, kill it; the lock then clears itself." >&2
    echo "  Otherwise this is a QUEUE, not a fault: someone else is building." >&2
    echo "  Re-run the same command. This gave up early on purpose so that an" >&2
    echo "  agent is still alive to retry rather than killed mid-wait." >&2
    exit 75   # EX_TEMPFAIL — a retryable condition, not a build failure
  fi
  sleep "$POLL"
  waited=$((waited + POLL))
done

export HARNESS_BUILD_LOCK_HELD=1
echo "$$" > "$LOCK_DIR/pid"
echo "$*" > "$LOCK_DIR/cmd"
date "+%Y-%m-%dT%H:%M:%SZ" > "$LOCK_DIR/started"

# Release on every exit path, including interrupt — a lock leaked by a killed
# build is the failure mode that makes people delete lock files by hand and
# then disable locking altogether.
cleanup() {
  rm -f "$LOCK_DIR/pid" "$LOCK_DIR/cmd" "$LOCK_DIR/started" 2>/dev/null
  rmdir "$LOCK_DIR" 2>/dev/null
}
trap cleanup EXIT INT TERM

[ "$waited" -gt 0 ] && echo "build-lock: acquired after ${waited}s" >&2

"$@"
exit $?
