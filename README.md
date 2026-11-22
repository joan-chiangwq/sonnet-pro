# Sonnet Pro

A starter kit for building simple apps with **Claude Code on a Claude Pro plan,
using Sonnet** — fast, inside usage limits, and without shipping broken work.

Two agents (a builder and a reviewer), two lanes (Quick and Standard), and a few
hard rules that scripts and hooks enforce, so quality doesn't depend on the
model remembering.

## Quick start

1. Click **Use this template** (or clone), open the folder in Claude Code.
2. Type `/start`. Share any documents you already have (a PRD, notes, a pitch);
   answer the few questions they don't cover.
3. Read the one-page idea, then approve it by typing
   `! python3 scripts/move.py approve` (only you can approve).
4. Turn on **accept edits** mode (Shift+Tab) so you're not asked about every file.

From then on it builds stage by stage and tells you what now works. If a usage
limit hits, keep the session open and say **continue** when it resets.

## You need

- Claude Code with a Claude Pro (or higher) plan
- `git` and Python 3
- For a web app or backend: Node.js. For an iPhone app: Xcode.

## What's inside

| Path | What it is |
|---|---|
| `CLAUDE.md`, `WORKFLOW.md` | The rules (short) and how it all works (one page) |
| `.claude/agents/` | `builder` and `reviewer` |
| `.claude/skills/start/` | The setup conversation |
| `.claude/skills/cook/` | Coding standards, from [ndisisnd/cook](https://github.com/ndisisnd/cook) |
| `.claude/kit.json` | The project's checks — tailored during setup |
| `scripts/` | `move.py` (status changes), `status.py`, `check.py`, `ship.py`, hooks, tests |
| `templates/` | Starting settings for web, iPhone and backend apps |
| `docs/IDEA.md`, `PROJECT.md`, `planning/board.md` | Filled in by `start` |

Check the kit itself: `python3 -m unittest discover -s scripts/tests`.

## Credits

Coding standards by [cook](https://github.com/ndisisnd/cook).
