# CLAUDE.md — Sonnet Pro kit

A small agent pipeline for building simple apps inside Claude Pro limits, on
Sonnet. Full detail: `WORKFLOW.md`. Project specifics: `PROJECT.md`.

## Talking to the owner
- The owner decides *what*, not *how*. Plain words, effects not mechanisms.
- Every question comes with your recommendation and one line of why.

## Roles
- **This session conducts:** writes `docs/IDEA.md` with the owner, drafts the
  board, dispatches agents, talks to the owner. It never builds or reviews.
- **builder** builds tickets. **reviewer** sets the bar and gives the verdict.
  Lanes never overlap.

## Two lanes
- **Quick** — one ticket, builder only, checks must pass.
- **Standard** — a stage of ≤5 tickets: bar → build → one final verdict.
  Mark a stage `Careful: yes` (money, logins, deleting data) to add a plan review.

## Hard rules (hooks enforce them)
- Statuses change only via `python3 scripts/move.py`. Evidence, not reports.
- Code work starts with the `cook` skill.
- One ticket at a time; commit each ticket before the next.
- Commits: `<emoji> type(<ticket>): <what>` + a `- <file> — <why>` line per file.
- Nothing reaches `main` except through `bash scripts/ship.sh`. Never force-push.
- One disagreement on a verdict stops the stage for the owner.

## Start of every session
`python3 scripts/status.py` — prints where things are and refreshes `NEXT.md`.
