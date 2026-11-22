#!/usr/bin/env bash
# Install the wake-up timer: the pipeline pings the owner when it stalls.
#
# Why this exists. Nothing in this pipeline restarts itself — agents are
# processes inside a session, and when a session ends or an agent dies, the
# pipeline stops in a way that looks exactly like a working pipeline being
# quiet. The stall sensor (pipeline-pulse.py) can already tell the
# difference; this installs the thing that RUNS it when no session is open:
# a per-user scheduler job that fires `pipeline-pulse.py cron` every
# N minutes and posts a desktop notification only when work is actionable
# and idle. Snoozes (`pipeline-pulse.py snooze N "why"`) are respected, so
# an intentional pause never pings.
#
#   bash scripts/install-pulse-timer.sh [minutes]     # default 15
#   bash scripts/install-pulse-timer.sh --uninstall
#   bash scripts/install-pulse-timer.sh --dry-run     # print, install nothing
#
# macOS: installs a launchd agent under ~/Library/LaunchAgents.
# Linux:  prints the equivalent crontab line instead (add it with crontab -e).
# The timer is PER MACHINE — install it again on any second machine.
set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null)}"
[ -d "$ROOT" ] || { echo "PULSE-TIMER: not inside a git repository" >&2; exit 1; }

MINUTES=15
DRY=0
case "${1:-}" in
  --uninstall)
    LABEL="com.harness.pulse.$(basename "$ROOT")"
    launchctl unload "$HOME/Library/LaunchAgents/$LABEL.plist" 2>/dev/null
    rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
    echo "PULSE-TIMER: uninstalled ($LABEL)"
    exit 0 ;;
  --dry-run) DRY=1 ;;
  "") : ;;
  *) MINUTES="$1"
     printf '%s' "$MINUTES" | grep -Eq '^[0-9]+$' || {
       echo "usage: install-pulse-timer.sh [minutes|--uninstall|--dry-run]" >&2; exit 1; } ;;
esac

LABEL="com.harness.pulse.$(basename "$ROOT")"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PYTHON="$(command -v python3)"

CONTENT="<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">
<plist version=\"1.0\"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$PYTHON</string>
    <string>$ROOT/scripts/pipeline-pulse.py</string>
    <string>cron</string>
  </array>
  <key>StartInterval</key><integer>$((MINUTES * 60))</integer>
  <key>EnvironmentVariables</key><dict>
    <key>CLAUDE_PROJECT_DIR</key><string>$ROOT</string>
  </dict>
</dict></plist>"

if [ "$DRY" = "1" ]; then
  echo "PULSE-TIMER (dry run): would write $PLIST"
  echo "$CONTENT"
  exit 0
fi

if [ "$(uname)" != "Darwin" ]; then
  echo "PULSE-TIMER: not macOS — add this line with 'crontab -e' instead:"
  echo "*/$MINUTES * * * * CLAUDE_PROJECT_DIR=$ROOT $PYTHON $ROOT/scripts/pipeline-pulse.py cron"
  exit 0
fi

mkdir -p "$HOME/Library/LaunchAgents"
printf '%s\n' "$CONTENT" > "$PLIST"
launchctl unload "$PLIST" 2>/dev/null
launchctl load "$PLIST" || { echo "PULSE-TIMER: launchctl load failed" >&2; exit 1; }
echo "PULSE-TIMER: installed — checks every ${MINUTES}m; notifies only when the"
echo "  pipeline is idle with actionable work. Snooze respected. Uninstall with"
echo "  bash scripts/install-pulse-timer.sh --uninstall"
