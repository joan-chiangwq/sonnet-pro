#!/usr/bin/env bash
# Merge one finished ticket branch and record it — as a single, resumable act.
#
# Why this exists. Merging used to be four separate steps the planner performed
# by hand: merge the branch, run the sensors, advance the ticket, log the merge.
# Once a planner died between step one and step three three times over.
# The code was merged and safe; the board still said `building`. Nothing was
# lost, but the epic sat idle until a heartbeat noticed the mismatch — twice for
# well over an hour, once overnight. A gap between "done" and "recorded" is a
# gap something will eventually die in.
#
# So the four steps become one command that is safe to re-run: it detects what
# already happened and continues from there rather than repeating it.
#
#   bash scripts/merge-ticket.sh E3a-T1 E3a-T1-worktree-branch
#
# It grants no new authority. The ticket still advances only through
# advance-status.py, which re-runs scripts/sensors.sh as evidence and refuses a
# red tree — so this can never mark something built that has not passed.
#
# Exit 0 = merged and recorded (or already was). Exit 1 = stopped, with the
# reason and the state it left behind printed.
set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}"
[ -d "$ROOT" ] || { echo "MERGE-TICKET: not inside a git repository" >&2; exit 1; }
cd "$ROOT" || exit 1

TICKET="${1:-}"
BRANCH="${2:-}"

if [ -z "$TICKET" ] || [ -z "$BRANCH" ]; then
  echo "usage: bash scripts/merge-ticket.sh <E<n>[a-z]-T<m>> <branch>" >&2
  echo "  the branch is the builder's worktree branch, which is NOT named for" >&2
  echo "  the ticket — read it from the worktree list or the builder's report." >&2
  exit 1
fi

if ! printf '%s' "$TICKET" | grep -Eq '^E[0-9]+[a-z]?-T[0-9]+$'; then
  echo "MERGE-TICKET: '$TICKET' is not a ticket id (expected E2a-T4 or E3-T1)" >&2
  exit 1
fi

# A worktree has its own HEAD; merging there lands the work on the wrong branch
# and leaves the feature branch untouched while everything claims success.
case "$ROOT" in
  */.claude/worktrees/*)
    echo "MERGE-TICKET: this is a builder worktree. Merges happen in the main" >&2
    echo "  checkout, on the feature branch — otherwise the work lands nowhere" >&2
    echo "  the next builder will inherit it from." >&2
    exit 1 ;;
esac

if ! git rev-parse --verify --quiet "$BRANCH" >/dev/null; then
  echo "MERGE-TICKET: branch '$BRANCH' does not exist" >&2
  exit 1
fi

say() { echo "MERGE-TICKET: $*"; }

# --- Step 0: what state is this ticket already in? ---------------------------
# Re-running after a crash must continue, not repeat. Both facts are read from
# the tree itself, never from a note someone remembered to leave.
CURRENT="$(grep -hoE "\b${TICKET}\b.*status: [a-z-]+" planning/boards/*.md 2>/dev/null \
           | grep -oE 'status: [a-z-]+' | head -1 | cut -d' ' -f2)"

if [ "$CURRENT" = "built" ]; then
  say "$TICKET is already 'built' — nothing to do."
  exit 0
fi

# --- Step 1: merge, unless the branch is already in ---------------------------
if git merge-base --is-ancestor "$BRANCH" HEAD 2>/dev/null; then
  say "'$BRANCH' is already merged into $(git rev-parse --abbrev-ref HEAD)."
  say "  Continuing to verification and recording — this is the resume path,"
  say "  and it is exactly the state a planner that died mid-merge leaves behind."
else
  say "merging '$BRANCH' into $(git rev-parse --abbrev-ref HEAD)…"
  if ! git merge --no-ff --no-edit "$BRANCH"; then
    say "MERGE CONFLICT — stopped, nothing recorded."
    say "  Resolve against the plan's interface contracts (never by taking one"
    say "  side blindly), commit, then re-run this exact command."
    exit 1
  fi
fi

# --- Step 2: verify and record, in one gated step -----------------------------
# advance-status.py runs scripts/sensors.sh itself as the evidence for
# building -> built. Calling it directly means the tree is verified once, by the
# gate, rather than twice by two callers who might disagree.
say "verifying and recording (advance-status runs the full sensor suite)…"
if python3 scripts/advance-status.py "$TICKET" built; then
  bash scripts/plog.sh planner merge "$TICKET" "merged and recorded in one step" 2>/dev/null
  say "$TICKET merged, verified and recorded."
  exit 0
fi

say "STOPPED: the merge is in place but $TICKET was NOT recorded as built."
say "  advance-status refused, which means the evidence check failed — almost"
say "  always a red sensor run on the merged state, or a missing/unfilled
  work log at planning/worklogs/$TICKET.md. The merge is deliberately"
say "  left in place so no conflict resolution is lost."
say "  Fix the failure, then re-run this exact command: it will skip the merge"
say "  and go straight to verifying again."
exit 1
