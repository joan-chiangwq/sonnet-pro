#!/usr/bin/env bash
# The ONLY sanctioned way to write CHANGELOG.md.
#
#   bash scripts/changelog.sh <actor> <scope> "<summary>"
#
# actor:   pm | reviewer | engineer | qa | orchestrator | hook | human
# scope:   the document/area touched — a PRD key (core-flows), master-prd, board,
#          harness, an epic (E2), or a ticket (E2-T3)
# summary: <=12 words, plain, says WHY not just what. No newlines.
#
# Writes `- HH:MM · actor · scope · summary` as the newest entry under today's date
# heading (created if absent). Dates/times are LOCAL — this is human-facing product
# history. (planning/.state/pipeline.log stays UTC; it is the machine stream.)
#
# A substantive entry REPLACES that day's auto-logged
# "hook · <scope> · document updated" placeholder, so real context never duplicates
# the hook's bookkeeping. Identical entries are not repeated.
#
# Token discipline: one short call per meaningful change — the hook already records
# THAT a document changed, so only add the reasoning a machine cannot see.
set -u

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
FILE="$ROOT/CHANGELOG.md"

die() { echo "CHANGELOG: $1" >&2; exit 1; }

[ $# -ge 3 ] || die 'usage: changelog.sh <actor> <scope> "<summary>"'

actor="$1"; scope="$2"; shift 2
summary="$*"

case "$actor" in
  pm|reviewer|engineer|qa|orchestrator|hook|human) ;;
  *) die "unknown actor '$actor' (pm|reviewer|engineer|qa|orchestrator|hook|human)" ;;
esac

summary="$(printf '%s' "$summary" | tr '\n|' '  ' | sed 's/  */ /g; s/^ //; s/ $//')"
[ -n "$summary" ] || die "summary is empty"
[ -n "$scope" ]   || die "scope is empty"

words=$(printf '%s' "$summary" | wc -w | tr -d ' ')
[ "$words" -le 12 ] || die "summary is $words words; keep it to 12 or fewer"

[ -f "$FILE" ] || die "$FILE not found"

heading="## $(date +%Y-%m-%d)"
entry="- $(date +%H:%M) · ${actor} · ${scope} · ${summary}"

tmp="$FILE.tmp.$$"
AWK_HEADING="$heading" AWK_ENTRY="$entry" AWK_SCOPE="$scope" awk '
  BEGIN {
    heading     = ENVIRON["AWK_HEADING"]
    entry       = ENVIRON["AWK_ENTRY"]
    placeholder = "· hook · " ENVIRON["AWK_SCOPE"] " · document updated"
    inday = 0; ins = 0
  }
  {
    # Open todays section: new entry goes first (newest-first within the day).
    if ($0 == heading) { print; print ""; print entry; ins = 1; inday = 1; next }

    if (inday) {
      if ($0 ~ /^## /) { print ""; inday = 0; print; next }  # leaving the day block
      if ($0 == "") next                                     # re-emitted on exit
      if (index($0, placeholder)) next                        # superseded by this entry
      if ($0 == entry) next                                   # never duplicate
      print; next
    }
    print
  }
  END { if (!ins) print "NEEDS_NEW_SECTION" }
' "$FILE" > "$tmp" || die "failed to rewrite $FILE"

if grep -q '^NEEDS_NEW_SECTION$' "$tmp"; then
  grep -v '^NEEDS_NEW_SECTION$' "$tmp" > "$tmp.2" && mv "$tmp.2" "$tmp"
  awk -v heading="$heading" -v entry="$entry" '
    !ins && /^---$/ { print; print ""; print heading; print ""; print entry; ins = 1; next }
    { print }
    END { if (!ins) { print ""; print heading; print ""; print entry } }
  ' "$tmp" > "$tmp.2" && mv "$tmp.2" "$tmp"
fi

mv "$tmp" "$FILE"
echo "logged: $entry"
