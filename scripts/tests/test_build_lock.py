#!/usr/bin/env python3
# STACK ADAPTER FIXTURES — these tests exercise a stack-specific sensor and
# reference its toolchain by name; adapt alongside the script they pin.
"""Fixtures for the build lock.

Run: python3 scripts/tests/test_build_lock.py

Two toolchain builds started at once share `build/`, `.dart_tool/` and
the toolchain's caches, and they do not fail cleanly — one wedges at 0% CPU looking
exactly like a slow first build. That is not hypothetical: a device run and
qa-engineer's suite were launched in parallel here, and the first build sat
for five minutes accumulating ten seconds of CPU.

The lock is only worth having if it actually excludes, actually releases, and
actually recovers from a killed holder. A lock that leaks gets deleted by hand
once and disabled forever after, so the stale-recovery case matters as much as
the mutual-exclusion one.
"""
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = os.path.join(os.path.dirname(HERE), "build-lock.sh")


def lock_env(lock_dir):
    """The caller's environment pointed at a scratch lock. Drops the
    already-held flag: sensors run under the real lock, and a child that
    inherits it skips locking, so the fixture would test nothing."""
    env = {k: v for k, v in os.environ.items() if k != "HARNESS_BUILD_LOCK_HELD"}
    env["HARNESS_BUILD_LOCK"] = lock_dir
    return env


def run(args, lock_dir, timeout=30, wait_timeout=None):
    env = lock_env(lock_dir)
    if wait_timeout is not None:
        env["HARNESS_BUILD_LOCK_TIMEOUT"] = str(wait_timeout)
    return subprocess.run(["bash", LOCK] + args, capture_output=True, text=True,
                          timeout=timeout, env=env)


def main():
    failures = []

    def check(name, cond, detail=""):
        print(f"  {'PASS' if cond else 'FAIL'}  {name}")
        if not cond:
            failures.append(f"{name} {detail}".strip())

    with tempfile.TemporaryDirectory() as tmp:
        lock_dir = os.path.join(tmp, "build.lock")

        # --- the command runs, and its exit code is passed through ---
        r = run(["true"], lock_dir)
        check("a command runs under the lock", r.returncode == 0, f"rc={r.returncode}")

        r = run(["bash", "-c", "exit 42"], lock_dir)
        check("the command's exit code is passed through, not swallowed",
              r.returncode == 42, f"rc={r.returncode}")

        check("the lock is released on exit", not os.path.exists(lock_dir))

        # --- output reaches the caller ---
        r = run(["bash", "-c", "echo hello-from-build"], lock_dir)
        check("stdout reaches the caller", "hello-from-build" in r.stdout)

        # --- mutual exclusion: the real point ---
        marker = os.path.join(tmp, "order.txt")
        first = subprocess.Popen(
            ["bash", LOCK, "bash", "-c", f"echo start-A >> {marker}; sleep 3; echo end-A >> {marker}"],
            env=lock_env(lock_dir),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)  # let A take the lock
        second = subprocess.run(
            ["bash", LOCK, "bash", "-c", f"echo start-B >> {marker}"],
            env=lock_env(lock_dir),
            capture_output=True, text=True, timeout=30)
        first.wait(timeout=30)
        order = open(marker).read().split()
        check("the second build waits for the first, it does not interleave",
              order == ["start-A", "end-A", "start-B"], f"got {order}")
        check("waiting is reported, so a queue is not mistaken for a hang",
              "waiting" in second.stderr or "acquired after" in second.stderr,
              second.stderr.strip()[:80])

        # --- a killed holder must not block every future build forever ---
        os.makedirs(lock_dir, exist_ok=True)
        with open(os.path.join(lock_dir, "pid"), "w") as f:
            f.write("999999")          # a pid that cannot be alive
        with open(os.path.join(lock_dir, "cmd"), "w") as f:
            f.write("pretend-dead-build")
        r = run(["true"], lock_dir, timeout=30)
        check("a stale lock from a killed build is cleared, not waited on",
              r.returncode == 0 and "stale" in r.stderr, r.stderr.strip()[:80])

        # --- a genuinely held lock times out with a diagnosis, not silence ---
        held = subprocess.Popen(
            ["bash", LOCK, "sleep", "10"],
            env=lock_env(lock_dir),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        r = run(["true"], lock_dir, timeout=30, wait_timeout=3)
        held.kill(); held.wait(timeout=10)
        check("timing out names the holder rather than failing silently",
              r.returncode == 75 and "TIMED OUT" in r.stderr and "holder pid" in r.stderr,
              f"rc={r.returncode}")

        # --- misuse is rejected clearly ---
        r = run([], lock_dir)
        check("calling it with no command is a usage error", r.returncode == 64)

    print()
    if failures:
        print(f"{len(failures)} failed:", *failures, sep="\n  ", file=sys.stderr)
        sys.exit(1)
    print("all build-lock fixtures pass")


if __name__ == "__main__":
    main()
