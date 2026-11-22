#!/usr/bin/env bash
# Standardised pipeline logger — the ONLY sanctioned log format.
#   Usage: bash scripts/plog.sh <actor> <event> <ref> ["note"]
#   Line:  <utc>|<actor>|<event>|<ref>|<note>
#
# actor: pm | reviewer | engineer | qa | orchestrator | hook | script | sensors
# Agent-logged events: report | verdict | gap | merge | note   (keep notes <=10 words)
# Machine-logged events (never log these yourself): transition | bounce | dispatch | deny | run
set -u
dir="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/.." && pwd)}/planning/.state"
mkdir -p "$dir"
# One entry per line, always: a note carrying a newline split one entry into
# two and the owner-report audit could no longer read it.
note=$(printf '%s' "${4:-}" | tr '\n\r\t' '   ' | tr -s ' ')
printf '%s|%s|%s|%s|%s\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${1:?actor}" "${2:?event}" "${3:?ref}" "$note" \
  >> "$dir/pipeline.log"
