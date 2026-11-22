#!/usr/bin/env bash
# Release an epic — records first, merge second, push last, as one resumable act.
#
# Why this exists. The release used to be four separate steps qa-engineer
# performed by hand: record the release, merge the feature into main, push,
# write the note. In real use they happened out of order — code was pushed to
# main first and the records that account for it were committed after — so the
# remote briefly showed shipped code whose own board still read unreleased. A
# gap between "shipped" and "recorded" is a gap something will eventually die
# in, and on the remote it is public.
#
# So the steps become one command with the order built in:
#
#   1. records  — advance-status.py E<n> released (evidence-gated; commits the
#                 board and ledgers on the epic's stage branch)
#   2. clean    — refuses to continue while any pipeline record is uncommitted
#   3. push the stage branch (owner ruling 2026-10-24: "push to that branch
#      then push to main")
#   4. merge    — stage -> main with --no-ff, records and code in one merge
#   5. push main, then merge main back into the planning branch
#      feature/<prd-key> and push it, so the next stage starts current.
#   --no-push skips every push and prints the exact commands for the owner.
#
# The stage branch is feature/<prd-key>-<epic> (scripts/start-stage.sh). An
# epic built before stage branches existed releases from feature/<prd-key>.
#
#   bash scripts/release-epic.sh E4 [--no-push]
#
# Safe to re-run at any point: each step detects what already happened and
# continues. It grants no new authority — the status still moves only through
# advance-status.py, which runs the sensors and re-reads holds at the verdict.
# The guard_push.py hook refuses ad-hoc pushes of main precisely so that this
# ordered path is the only one.
set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}"
[ -d "$ROOT" ] || { echo "RELEASE: not inside a git repository" >&2; exit 1; }
cd "$ROOT" || exit 1

EPIC="${1:-}"
PUSH=1
[ "${2:-}" = "--no-push" ] && PUSH=0

if ! printf '%s' "$EPIC" | grep -Eq '^E[0-9]+[a-z]?$'; then
  echo "usage: bash scripts/release-epic.sh <E<n>[a-z]> [--no-push]" >&2
  exit 1
fi

case "$ROOT" in
  */.claude/worktrees/*)
    echo "RELEASE: this is a builder worktree — releases happen in the main checkout." >&2
    exit 1 ;;
esac

say() { echo "RELEASE: $*"; }

# --- Step 0: resolve the epic's board, source PRD and current status ---------
read -r STATUS PRD <<EOF
$(python3 - "$EPIC" <<'PY'
import re, sys, glob
epic = sys.argv[1]
for path in glob.glob("planning/boards/*.md"):
    text = open(path, encoding="utf-8").read()
    m = re.search(rf"^###\s+{re.escape(epic)}\s+—.*?\[source:\s*planning/prds/([\w.-]+)\.md\]",
                  text, re.M)
    if not m:
        continue
    st = re.search(rf"^###\s+{re.escape(epic)}\s+—[^\n]*\n[^\n]*Status:\s*([a-z-]+)",
                   text, re.M)
    print((st.group(1) if st else "unknown"), m.group(1))
    sys.exit(0)
print("absent", "-")
PY
)
EOF

if [ "$STATUS" = "absent" ]; then
  echo "RELEASE: $EPIC is not on any board under planning/boards/" >&2
  exit 1
fi
PLAN="feature/$PRD"
FEATURE="$PLAN"
if git rev-parse --verify --quiet "feature/$PRD-$EPIC" >/dev/null; then
  FEATURE="feature/$PRD-$EPIC"
fi
say "$EPIC (source PRD: $PRD, branch: $FEATURE) is at '$STATUS'."

# --- Step 1: the record, on the feature branch, evidence-gated ---------------
if [ "$STATUS" != "released" ]; then
  HERE="$(git rev-parse --abbrev-ref HEAD)"
  if [ "$HERE" != "$FEATURE" ]; then
    echo "RELEASE: recording happens on the feature branch, and you are on '$HERE'." >&2
    echo "  git switch $FEATURE   — then re-run this exact command." >&2
    exit 1
  fi
  say "recording the release (advance-status runs the evidence checks)…"
  if ! python3 scripts/advance-status.py "$EPIC" released; then
    say "STOPPED: advance-status refused — the evidence gate failed. Nothing merged, nothing pushed."
    exit 1
  fi
fi

# --- Step 2: every record must be committed before anything moves ------------
if [ -n "$(git status --porcelain -- planning CHANGELOG.md 2>/dev/null)" ]; then
  say "STOPPED: uncommitted pipeline records under planning/ or CHANGELOG.md."
  say "  Commit them (they are the release's account of itself), then re-run."
  say "  The push comes last, after the records — never before."
  exit 1
fi

HAVE_REMOTE=0
git remote get-url origin >/dev/null 2>&1 && HAVE_REMOTE=1

# --- Step 3: push the stage branch first (owner ruling) ------------------------
if [ "$PUSH" = "1" ] && [ "$HAVE_REMOTE" = "1" ]; then
  say "pushing '$FEATURE'…"
  if ! git push origin "$FEATURE"; then
    say "STOPPED: pushing '$FEATURE' failed. Nothing merged. Fix the remote, then re-run."
    exit 1
  fi
fi

# --- Step 4: the release merge, records and code together --------------------
if git merge-base --is-ancestor "$FEATURE" main 2>/dev/null; then
  say "'$FEATURE' is already merged into main — continuing to the push (resume path)."
else
  say "merging '$FEATURE' into main (--no-ff)…"
  git switch main >/dev/null 2>&1 || { echo "RELEASE: cannot switch to main" >&2; exit 1; }
  if ! git merge --no-ff --no-edit -m "✨ feat(${EPIC}): release ${PRD}" "$FEATURE"; then
    git merge --abort 2>/dev/null
    say "MERGE CONFLICT — aborted, main is untouched."
    say "  Per the merge rules: pull main INTO '$FEATURE', resolve there (so main"
    say "  is never the broken one), then re-run this exact command."
    exit 1
  fi
fi
bash scripts/plog.sh qa merge "$EPIC" "release merge to main" 2>/dev/null || true

# --- Step 5: push main LAST, then bring the planning branch up to date -----------
sync_plan() {
  [ "$PLAN" = "$FEATURE" ] && return 0
  git rev-parse --verify --quiet "$PLAN" >/dev/null || return 0
  git merge-base --is-ancestor main "$PLAN" 2>/dev/null && return 0
  git switch "$PLAN" >/dev/null 2>&1 || { say "note: could not switch to '$PLAN' to sync it; do it before the next stage."; return 0; }
  if git merge --no-edit main >/dev/null 2>&1; then
    say "merged main into planning branch '$PLAN'."
  else
    git merge --abort 2>/dev/null
    say "note: merging main into '$PLAN' conflicts — resolve on '$PLAN' before the next stage."
  fi
  git switch main >/dev/null 2>&1 || true
}

if [ "$HAVE_REMOTE" = "0" ]; then
  sync_plan
  say "no 'origin' remote — merge and records are complete locally."
  say "  When a remote exists: git push origin $FEATURE && git push origin main && git push origin $PLAN"
  exit 0
fi
if [ "$PUSH" = "0" ]; then
  sync_plan
  say "merge and records complete. Pushes were skipped (--no-push):"
  say "  git push origin $FEATURE && git push origin main && git push origin $PLAN"
  exit 0
fi
say "pushing main — the release's final act…"
if git push origin main; then
  sync_plan
  if [ "$PLAN" != "$FEATURE" ] && git rev-parse --verify --quiet "$PLAN" >/dev/null; then
    git push origin "$PLAN" || say "note: pushing '$PLAN' failed; main and '$FEATURE' are published."
  fi
  bash scripts/plog.sh qa note "$EPIC" "released and pushed" 2>/dev/null || true
  say "$EPIC released: records committed, '$FEATURE' pushed, merged to main, main pushed."
  exit 0
fi
say "STOPPED: pushing main failed. The merge and records are safe locally —"
say "  fix the remote (or run with --no-push and hand the commands to the owner),"
say "  then re-run this exact command; it will skip straight to the push."
exit 1
