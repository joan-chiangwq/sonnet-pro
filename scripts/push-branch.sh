#!/usr/bin/env bash
# Back a branch up to GitHub at the end of its piece of work — the one sanctioned
# push outside a release (owner ruling 2026-10-27: "upload at the end of every
# branch").
#
#   bash scripts/push-branch.sh [<branch>]     # default: the current branch
#
# Two shapes, both records-first:
#   * a feature or stage branch (`feature/…`) — pushed as a backup of unfinished
#     work. It does NOT merge into main: main holds released features and
#     infrastructure only (GIT.md "main is always releasable"); release-epic.sh
#     is still the one path that merges a feature.
#   * `main` — infrastructure only (harness fixes, master PRD). Pushed after the
#     harness fixtures pass, so the remote's trunk is never a broken harness.
#     Releases keep pushing main through release-epic.sh.
#
# Refuses, naming the fix, when: pipeline records are uncommitted (the
# push-before-records failure guard_push.py exists for), the branch is not
# local, or the main fixtures fail. Never force-pushes.
set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}"
[ -d "$ROOT" ] || { echo "PUSH: not inside a git repository" >&2; exit 1; }
cd "$ROOT" || exit 1

BRANCH="${1:-$(git rev-parse --abbrev-ref HEAD)}"
say() { echo "PUSH: $*"; }

git rev-parse --verify --quiet "refs/heads/$BRANCH" >/dev/null \
  || { say "no local branch '$BRANCH'"; exit 1; }
case "$BRANCH" in
  main|feature/*) ;;
  *) say "'$BRANCH' is not main or a feature branch — nothing else is published"; exit 1 ;;
esac

if [ -n "$(git status --porcelain)" ]; then
  say "uncommitted changes — commit the records first, then push (records travel with the code)"
  git status --short >&2
  exit 1
fi

if [ "$BRANCH" = "main" ]; then
  if [ "$(git rev-parse --abbrev-ref HEAD)" != "main" ]; then
    say "switch to main first, so its harness fixtures are what gets checked"; exit 1
  fi
  # GIT_TRACE2_EVENT=0: see sensors.sh — a trace2 listener races fixture cleanup.
  for t in scripts/tests/test_*.py; do
    GIT_TRACE2_EVENT=0 python3 "$t" >/dev/null 2>&1 || { say "harness fixture failed: $t — main is not pushed"; exit 1; }
  done
fi

git push -u origin "$BRANCH" || { say "git push failed — nothing changed on the remote"; exit 1; }
bash scripts/plog.sh orchestrator note "$BRANCH" "pushed to origin (push-branch.sh)" 2>/dev/null || true
say "$BRANCH is on GitHub"
