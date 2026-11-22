#!/usr/bin/env bash
# Create (or resume) a feature's branch — mechanically, as the feature's first act.
#
# Why this exists. "product-manager creates feature/<prd-key> off main as its
# first act" was a prose rule, and in real use it simply didn't happen on its
# own — work started on whatever branch was checked out, which is how one
# feature ended up built on another's branch and neither could release alone.
# A rule that lives only in an agent's memory is a rule that skips.
#
#   bash scripts/start-feature.sh <prd-key>        # e.g. 02-accounts
#
# What it does, in order: refuses to run in a builder worktree; switches to an
# existing feature/<prd-key> if one exists (resume path); otherwise switches to
# main, fast-forwards it from origin when a remote exists, creates the branch,
# and logs the act to the pipeline log so the pulse and the digest can see it.
# Exit 0 = standing on feature/<prd-key>. Anything else = stopped, with why.
set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}"
[ -d "$ROOT" ] || { echo "START-FEATURE: not inside a git repository" >&2; exit 1; }
cd "$ROOT" || exit 1

KEY="${1:-}"
if ! printf '%s' "$KEY" | grep -Eq '^[a-z0-9][a-z0-9-]+$'; then
  echo "usage: bash scripts/start-feature.sh <prd-key>   (e.g. 02-accounts)" >&2
  exit 1
fi

case "$ROOT" in
  */.claude/worktrees/*)
    echo "START-FEATURE: this is a builder worktree — features start in the main checkout." >&2
    exit 1 ;;
esac

BRANCH="feature/$KEY"
say() { echo "START-FEATURE: $*"; }

if git rev-parse --verify --quiet "$BRANCH" >/dev/null; then
  git switch "$BRANCH" >/dev/null 2>&1 || { echo "START-FEATURE: could not switch to $BRANCH (dirty tree?)" >&2; exit 1; }
  say "'$BRANCH' already exists — switched to it (resume path)."
  exit 0
fi

git switch main >/dev/null 2>&1 || { echo "START-FEATURE: no 'main' branch to branch from" >&2; exit 1; }
if git remote get-url origin >/dev/null 2>&1; then
  git pull --ff-only origin main >/dev/null 2>&1 || \
    say "warning: could not fast-forward main from origin — branching from local main."
fi
git switch -c "$BRANCH" >/dev/null 2>&1 || { echo "START-FEATURE: could not create $BRANCH" >&2; exit 1; }
bash scripts/plog.sh pm note "$KEY" "feature branch created" 2>/dev/null || true
say "created '$BRANCH' off main. Everything about this feature lands here until release."
exit 0
