# CLAUDE.md — Sonnet Pro kit

A small agent pipeline for building simple apps inside Claude Pro limits, on
Sonnet. Full detail: `WORKFLOW.md`. Project specifics: `PROJECT.md`.

## Talking to the owner
- The owner decides *what*, not *how*. Plain words, effects not mechanisms.
- Every question comes with your recommendation and one line of why.

## Roles
- **This session conducts:** runs `/start` with the owner, writes the idea and
  board, dispatches agents, ships. It never writes app code or tests.
- **builder** builds tickets. **reviewer** sets the bar and gives the verdict.

## Two lanes
- **Quick** — one ticket, builder only, checks must pass.
- **Standard** — a stage of ≤5 tickets: bar → build → one final verdict.
  `Careful: yes` (money, logins, personal data, deleting) adds a plan review.

## Hard rules (hooks enforce them)
- Statuses change only via `python3 scripts/move.py` and `scripts/ship.py`.
- Code work starts with the `cook` skill.
- One ticket at a time; commit each before the next.
- Commits: `<emoji> type(<scope>): <what>` + a `- <file> — <why>` line per file.
- Only `ship.py` reaches main. No amend, rebase, reset or force-push.
- A second failed verdict stops the stage for the owner.
- Only the owner approves or restarts: they type `! python3 scripts/move.py approve`.
- After `ship.py`, tell the owner how to see what now works (it prints how).

## Every session
- New project, nothing approved: run the `/start` skill.
- Otherwise: `python3 scripts/status.py` and do its next step.
- Usage limit hit: stay in this session; say **continue** when it resets.
