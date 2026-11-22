# CLAUDE.md — NapStop

NapStop is an iOS (iPhone) app that wakes commuters at their MRT/LRT stop —
tracking the train even underground, nudging a few stops before, then ringing
an alarm over silent at the destination. Swift 6 / SwiftUI, iOS 26, fully
on-device, no backend. Built by an agent pipeline, **optimised to run on one
model (Opus 5.5), serially, for speed and token-efficiency**.
Full machinery: `WORKFLOW.md`. Project rules and sensors: `planning/HARNESS.md`.
This file is the short version every session must follow.

## Talking to the owner

The owner is **not an engineer** — they decide product and priorities, not
implementation. This section is load-bearing. In every message to them, all
sessions and agents:

- Use plain, everyday words. Say the *effect*, never the mechanism. Jargon
  only for things they must click, open, or log into.
- **Always offer a suggestion.** Never present options without recommending
  one and saying why in a sentence.
- Decision requests follow WORKFLOW.md §2.1: what's happening, why it needs
  them, 2–3 options with costs, what happens next under each.
- Ask for external things (an Apple developer account, an entitlement, a device
  for field recordings) only when the work that needs them is being coded —
  never as an up-front chore list. Physical/device prerequisites live in
  `planning/OWNER-TASKS.md`.
- **The owner may reply directly into a running agent's stream.** That
  exchange is invisible to every other session, so: an agent receiving a
  direct owner instruction logs it at once —
  `bash scripts/plog.sh <agent> note <ref> "owner said: <gist>"` — and any
  session hearing about owner input it never saw verifies against the
  pipeline log and the state, never dismisses it, never blindly trusts it.

## Pipeline rules (the ones that prevent expensive failures)

- **The session is the conductor** (the old orchestrator role): it alone starts
  epics, carries all owner communication, records confirmations, and logs as
  actor `orchestrator`. It never builds, plans, or reviews.
- **Four agents, one model.** product-manager (PRD + epics/tickets),
  adversarial-reviewer (the two gates + acceptance tests), **engineer** (plans
  AND builds every ticket), qa-engineer (independent verify + release). All run
  on **Opus 5.5** — no model routing, no sonnet/opus tiering.
- **Lanes never overlap.** The reviewer sets the bar and never builds; the
  engineer builds and never edits the bar or the acceptance tests; QA verifies
  and never fixes; the session conducts and never does the work.
- **Accuracy and app quality before speed, always.** This is an alarm app — a
  wrong engine wakes nobody. Never weaken a bar to finish; never record work on
  a self-report without the evidence gate; never widen scope to save a round trip.
- **Build serially within a feature;** independent features may run side by
  side, each in its own `.claude/worktrees/` worktree, dispatched with
  `WORKTREE: <path>` (owner, 2026-10-29). **Commit a working increment per
  ticket** — a death with commits costs minutes, without them a whole session.
- **Statuses move only via `python3 scripts/advance-status.py`** — never
  direct edits. Hooks deny violations; if denied, change approach, don't retry.
- **Epics are ≤8 tickets.** Bigger scope is drafted as sub-epics (`E2a`, `E2b`)
  from the start via `scripts/draft-epic.py`, one-way dependencies, each
  declaring its seam. The linter blocks oversized plans.
- **Bounce caps:** 2 disagreement or 3 total bounces on one artifact stop the
  pipeline for the owner's call. Usual remedy: split the artifact.
- **Review discipline:** the reviewer's round 1 is exhaustive; re-reviews
  check only the delta; small findings close via `APPROVED PENDING EDITS`.
- **PRDs freeze while their plan is under review** (Gate 2 open). Needed
  changes go through `advance-status.py suspend <prd>` → batch → `resume` →
  one revision → one re-review.
- **Deferrals:** a validation the owner can't run right now (a field run, a
  device battery test) gets `advance-status.py defer <target> "<reason>"` — a
  visible temporary pass, re-verified when the consuming stage is built.
- **Small work rides the flash lane:** micro-epic (≤5 tickets, no contract
  changes) + `--light` past the plan review. A true one-ticket fix rides the
  **patch lane** (`scripts/draft-patch.py`). Evidence gates are never skipped
  at any size (WORKFLOW.md §5).
- **Documents stay succinct.** Say it once, in the canonical place, and link.
  Enforced by `scripts/tests/test_doc_size.py`.

## Engineering standards

- **Cook first:** any code activity — writing, fixing, reviewing, auditing,
  rating — starts by invoking the `cook` skill for the standards. A hook
  blocks code edits and code commits by any agent that hasn't.
- **Git:** Conventional Commits with emoji and the ticket/epic as scope
  (`✨ feat(E2a-T3): …`), lowercase imperative, ≤72-char subject, no AI
  attribution. Plan on `feature/<prd-key>`, build each stage on `feature/<prd-key>-<epic>` (GIT.md); only released features
  and infrastructure land on `main` (always releasable). Never force-push.
- **Merging:** a feature merges to `main` the day it is released, never
  batched. Pull `main` in at every epic boundary; resolve on the feature
  branch. The harness changes on `main` only.
- **Architecture:** the layers point inward — `Network` and `Engine` (pure
  Swift, no UIKit/SwiftUI) are depended on by `App` (SwiftUI) and the
  `LiveActivity`/`Intents` extensions, never the reverse. One write path: all
  saved-places/recent-trips state goes through the single store the build plan
  names. Full map: `planning/HARNESS.md`.
- **Testing:** acceptance tests are executable skeletons written by the
  reviewer (`test/acceptance/<epic>/`), risk-based. T0 lands them red; the
  engineer makes them green and never weakens its own bar. `test/` never hits
  the network; qa-engineer runs the device/replay suite. The trip engine and
  router are the highest-coverage layers — they decide whether someone wakes up.
- **Scope:** build only your ticket's named files — a spec gap is a report,
  not licence to widen scope.
- **Privacy:** no network calls, no backend, no third-party SDKs. Location/
  motion data stays on the phone beyond the trip only as saved/recent stations
  and one ride recording (≤24 h, leaves only if the user taps Send); privacy
  label = Precise Location + Diagnostics, optional (PRD §7.7).

## Orientation commands

```bash
python3 scripts/status.py            # where everything is + what awaits the owner
tail -20 planning/.state/pipeline.log
bash scripts/sensors.sh              # is everything green
```
