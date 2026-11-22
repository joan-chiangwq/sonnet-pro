#!/usr/bin/env bash
# Start building one epic (a "stage") on its own branch.
#
# Why this exists. Owner ruling (2026-10-24): one branch per feature per stage,
# pushed to GitHub, then merged into main. Planning — the PRD, the board, the
# Gate 1/2 reviews — stays on `feature/<prd-key>`. When the engineer moves an
# epic to `building`, it cuts `feature/<prd-key>-<epic>` from the planning
# branch (with main merged in first, so the stage starts from the latest
# released code) and builds, verifies and releases the epic there. Every
# epic-scoped commit is then held to that branch by guard_commit_scope.py.
#
#   bash scripts/start-stage.sh <prd-key> <epic>      e.g. 01-network-data E1b
#
# Safe to re-run: an existing stage branch is simply switched to (resume path).
# Exit 0 = standing on feature/<prd-key>-<epic>. Anything else = stopped, with why.
set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}"
[ -d "$ROOT" ] || { echo "START-STAGE: not inside a git repository" >&2; exit 1; }
cd "$ROOT" || exit 1

KEY="${1:-}"
EPIC="${2:-}"
if ! printf '%s' "$KEY" | grep -Eq '^[a-z0-9][a-z0-9-]+$' \
   || ! printf '%s' "$EPIC" | grep -Eq '^E[0-9]+[a-z]?$'; then
  echo "usage: bash scripts/start-stage.sh <prd-key> <E<n>[a-z]>   (e.g. 01-network-data E1b)" >&2
  exit 1
fi

# A parallel feature (owner ruling 2026-10-29) starts its stages in its own
# worktree, which must be on the feature's planning branch.
case "$ROOT" in
  */.claude/worktrees/*)
    if [ "$(git rev-parse --abbrev-ref HEAD)" != "feature/$KEY" ]; then
      echo "START-STAGE: worktree is not on feature/$KEY — start the stage from the feature's own worktree." >&2
      exit 1
    fi ;;
esac

PLAN="feature/$KEY"
STAGE="feature/$KEY-$EPIC"
say() { echo "START-STAGE: $*"; }

if git rev-parse --verify --quiet "$STAGE" >/dev/null; then
  git switch "$STAGE" >/dev/null 2>&1 || { echo "START-STAGE: could not switch to $STAGE (dirty tree?)" >&2; exit 1; }
  say "'$STAGE' already exists — switched to it (resume path)."
  exit 0
fi

if ! git rev-parse --verify --quiet "$PLAN" >/dev/null; then
  echo "START-STAGE: no planning branch '$PLAN' — product-manager starts the feature first (start-feature.sh)." >&2
  exit 1
fi
if [ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ]; then
  echo "START-STAGE: uncommitted changes — commit them first; a stage starts from a clean tree." >&2
  exit 1
fi

git switch "$PLAN" >/dev/null 2>&1 || { echo "START-STAGE: could not switch to $PLAN" >&2; exit 1; }
# Bring released work in first, so the stage builds on what main already has.
if ! git merge-base --is-ancestor main "$PLAN" 2>/dev/null; then
  if ! git merge --no-edit main >/dev/null 2>&1; then
    git merge --abort 2>/dev/null
    echo "START-STAGE: merging main into '$PLAN' conflicts — resolve it on '$PLAN' first, then re-run." >&2
    exit 1
  fi
  say "merged main into '$PLAN'."
fi
git switch -c "$STAGE" >/dev/null 2>&1 || { echo "START-STAGE: could not create $STAGE" >&2; exit 1; }
bash scripts/plog.sh engineer note "$EPIC" "stage branch $STAGE created" 2>/dev/null || true
say "created '$STAGE' off '$PLAN'. Build, verify and release $EPIC here."
exit 0
