# HARNESS.md — the pipeline's guides and sensors

Adapted from Thoughtworks' harness-engineering framing: **guides** feed forward (each artifact gives the next agent a clearer target), **sensors** feed back (each change gets checked at the cheapest layer that can catch its failure). Every agent reads this file; the engineer treats the sensor commands as gates, not suggestions.

NapStop is an iOS (iPhone) MRT/LRT wake-up alarm, **Swift 6 / SwiftUI, iOS 26
deployment target**, iPhone-only for v1. It is a **Swift Package Manager
workspace**: pure-Swift `Engine` (trip state machine, stop detector, map
matcher, router — no UIKit/SwiftUI) and `Network` (bundled `network.json`
model, loader, search index) packages, consumed by the SwiftUI `App` target and
the `LiveActivity`/`Intents` widget/app-intent extensions. There is **no
backend and no third-party SDK** for v1 — everything runs on device. The source
of truth for trip state is the on-device trip engine; saved places, recent
trips and last-used defaults persist through one store (SwiftData or a small
JSON file) the build plan names. The app makes **no network
calls at all** (crash reports come only from Apple's TestFlight/App Store
reporting; ride recordings leave only via the user's own share sheet — PRD §7.7). Platform APIs it leans on:
Core Location, Core Motion, ActivityKit/WidgetKit, AlarmKit, App Intents.

## Pipeline

Canonical order, agent roles, state machine, and enforcement live in **WORKFLOW.md** (repo root) — one copy, referenced everywhere. Short version: product-manager (user-confirmed PRD) → Gate 1 → epics → engineer's build plan → Gate 2 (+ acceptance tests) → engineer builds every ticket serially on the feature branch → qa-engineer. Epics and tickets live one file per feature PRD under `planning/boards/`; `planning/BOARD.md` holds the ticket format that governs them. Live pipeline state is **generated into `planning/BOARD.md`** — `scripts/advance-status.py` refreshes the marked status block from the gate ledgers and the boards after every state change, so the overview is readable at a glance and still impossible to drift. Never hand-edit inside the markers; `python3 scripts/status.py` prints the same view. Statuses on any board move **only** via `scripts/advance-status.py`, which resolves a target across every board; hooks in `.claude/settings.json` deny out-of-order dispatches and direct status edits.

## Guides (feedforward chain)

```
docs/PRD.md  →  feature PRDs (planning/prds/)  →  epics + tickets (planning/boards/<prd-key>.md)
             →  build plans (per-epic, on that board)  →  acceptance tests (planning/tests/<epic>.md)
```

Each layer exists to remove a class of guessing from the next agent. If a builder had to guess, the failure is upstream — fix the guide (PRD/plan/spec), not just the code, so the next ticket can't repeat it.

## Sensors (feedback), by cost

### Computational — fast, deterministic, run constantly

Run **per-ticket, the moment the engineer finishes that ticket** — never batched to epic end; each ticket is sensed independently before it reaches `built`.

**Single entry point: `bash scripts/sensors.sh`** — the engineer, qa-engineer, and advance-status.py's evidence checks all call this one script, so "green" means the same thing everywhere. The table below is its spec:

| Sensor | Command | Gate |
|---|---|---|
| Static analysis | `swift build -Xswiftc -warnings-as-errors` | compiles clean; the Swift compiler is the analyzer, warnings promoted to errors so every ticket gets full type-checking (and Swift 6 strict concurrency) for free |
| Lint + formatting | `swift format lint --strict --recursive --configuration .swift-format <Swift trees>` | zero findings and zero diffs — the toolchain's bundled formatter, nothing to install (formatting is not a review conversation; `swift format -i` fixes it) |
| Test suite | `swift test --enable-code-coverage --xunit-output .build/test-results.xml` | all green; per-epic acceptance tests (planning/tests/) are the engineer's done-bar, re-verified independently by qa-engineer at release. Acceptance cases wired red at T0 carry the `.pending` trait (`test/support/Pending.swift`: disabled unless `NAPSTOP_RUN_PENDING=1`, the red-run switch) — removing it is how a ticket is declared done |
| Coverage | `python3 scripts/coverage-gate.py` | lines, app sources only: **safety tier ≥ 90 %** — `Router`, `Transfer`, `AlternateLeg`, `Search`, `ConfidentStation`, `LegSummary` (and `Engine` as feature 02 lands it); every other file ≥ 70 %. These decide whether someone wakes up |
| Structural checks | `python3 scripts/arch-check.py` | see Architecture-fitness below |
| Harness fixtures | `python3 scripts/tests/test_*.py` | all green. Runs **first and always**, before the toolchain check — these test the pipeline machinery itself (the board-protection hook's denials *and* its allowances, the generated status block, and the dispatch-readiness check), and the window before your toolchain exists is exactly when that machinery gets changed. A protection hook that quietly stopped biting would be invisible to every app-side sensor. |

(The Swift rows run once `Package.swift` exists — E1c-T0 creates it; `coverage-gate.py`, `arch-check.py` and the Swift case-execution adapter are in place on `main`. Before that, `sensors.sh` runs the harness and data-pipeline suites only.)

**Not in `sensors.sh` — the epic-boundary suite:**

| Sensor | Command | Who runs it |
|---|---|---|
| Device / UI suite | XCUITest on the owner's **iPhone 17 Pro** (command-line build + install — no simulator, no Xcode app: owner's 8 GB laptop can't run them; exception: 03 runs on one iOS simulator, its phone checks deferred to 04 — owner, 2026-10-30) via a wrapper that runs under `scripts/build-lock.sh` | **qa-engineer only**, at each **feature** boundary — the whole PRD, not each sub-epic. Drives the real app (launch, lifecycle, force-quit/relaunch, gestures, the slide-to-stop alarm, Live Activity). **Every command that builds or drives the app runs under `scripts/build-lock.sh`** — two Xcode builds started at once do not fail cleanly; the lock queues the second and names the holder. Kept out of `sensors.sh` so the per-ticket loop stays fast and device-free. (The **replay harness** — recorded GPS/accelerometer logs run through the engine, PRD §10.2 — is headless and runs inside the normal `swift test` suite, not here.) |

### Inferential — slow, judgment-based, reserved for checkpoints

adversarial-reviewer, only at its two gates: **PRD approval (Gate 1)** and **build-plan approval + acceptance-test authoring (Gate 2)**; plus an optional post-release intent audit on request. Not on every commit — judgment is expensive; spend it where a wrong document poisons everything downstream. The user-confirmation step at the very top (product-manager's requirements summary) is the cheapest sensor of all: the user reading one summary catches what no downstream agent can.

## Project-specific harnesses

### Maintainability
[Your analyzer + formatter + coverage thresholds above; CI red blocks a ticket from `built` status.]

### Architecture-fitness (structural tests that fail hard — `python3 scripts/arch-check.py`)

[Number and describe your structural checks here. Patterns that have earned
their place:]

1. **Persistence boundary:** no persistence-package import outside your data layer. UI and domain depend only on repository *interfaces*. Rationale: the domain must be testable without a device, a running app, or a live backend; the first screen that reaches straight into storage collapses that. Name any exemptions explicitly, confine them to one folder, and add a compensating check so the exemption cannot become a second door to the user's data.
2. **Single mutation path for user data:** all mutations go through the one repository the build plan names — screens never mutate persisted state directly, and nothing writes from two places. This is the single place behavior tests pin the rules that matter.
3. **Serial build, committed per ticket:** one engineer builds the epic's tickets in dependency order on the feature branch (no parallel instances within a feature; independent features may each run in their own worktree, dispatched with `WORKTREE: <path>` — owner, 2026-10-29), committing a working increment per ticket with the ticket id as the commit scope. `sensors.sh` + the ticket's acceptance cases must be green before `advance-status.py <ticket> built`. Rationale: a single serial engineer on one model is the fastest, most token-efficient path and removes the merge/collision class entirely; the evidence gate (sensors + acceptance + independent QA) is what keeps quality, not worktree isolation.
4. **Network isolation (NapStop has no backend):** the app makes no network call at all (PRD §7.7) — no networking import (`URLSession`, Apple's `Network` framework) anywhere in `Engine`, `RailNetwork` or `App`. **Unit tests never hit the network:** a networking import or call fails the structural check. The device/UI suite is exempt — exercising the real app is its purpose.
5. **Every source file opens with a plain-language doc-comment header.** A file that cannot introduce itself is not finished. [Keep if your owner reads the code; it is the mechanically-checkable floor of the commenting standard below.]
6. **Layer direction:** each layer imports only the layers the build plan's edge table names for it — the table is the specification, not a slogan. Failure output names the importing file, the imported file, and the violated edge.
7. **Deterministic engine:** `TripEngine` never reads the clock or randomness (02 PRD D2) — every time is an input, so a replay is byte-identical. `arch-check.py` refuses `Date()`, `Date.now`, clocks and `.random(` there; randomness lives in `TripReplay`.
8. **App logic stays headless:** `AppCore` imports Foundation, Observation and `RailNetwork` only (03 PRD D1) — never UI, sensors or `TripEngine`; the App target depends on it, never the reverse. `arch-check.py` enforces it.

### Behaviour
- adversarial-reviewer's acceptance tests (planning/tests/<epic>.md, written at Gate 2, from the PRD not the plan) = the feedforward spec.
- **T0 rule:** every epic's first ticket is `E<n>-T0 — wire every acceptance case as an executable, failing test`; every other ticket depends on it and inherits those tests as its done-bar. One canonical prose→code translation, a recorded red run for every case — the engineer never authors (or weakens) its own acceptance bar.
  - **Foundation carve-out:** the foundation epic is the one exception to "T0 is pure test-wiring." There is no test runner until the project is scaffolded, so its T0 is *"scaffold the project and the test harness **and** wire every foundation acceptance case as a failing test."* From the second epic onward the runner exists and T0 is pure test-wiring as normal.
- Builders running those tests to all-green = the feedback, re-verified independently by qa-engineer at release (a builder's word is not a sensor).
- **The end-to-end layer = the check that the assembled app actually runs.** The headless layers prove the logic is right, never that the product launches and works. The end-to-end suite drives the real app — and is the only thing that exercises real launch, lifecycle, on-device storage, sessions, and navigation. Deliberately excluded from `sensors.sh` (slow, environment-bound, occasionally flaky): the engineer keeps a fast headless per-ticket loop and qa-engineer runs this once per **feature** boundary.
- qa-engineer's independent whole-app suite (planning/tests/qa-suite.md) = the check against the first two sharing blind spots — deliberately derived from docs/PRD.md's journeys + the screen designs in docs/design/, never from the per-epic tests or the feature PRDs those tests came from. Runs at every epic boundary before release.

## Mechanical enforcement (hooks + scripts — full detail in WORKFLOW-ENFORCEMENT.md)

- **State machine:** epic `draft → planned → plan-approved → building → qa → released` (plus `qa → failed-qa → building|planned` rework); ticket `planned → building → built`. Only `scripts/advance-status.py` moves a status — a PreToolUse hook denies direct edits — and it enforces legal transitions plus evidence: `planning/tests/<epic>.md` exists before `plan-approved`; `sensors.sh` green before `built` and `qa`; and **every declared acceptance case actually ran** (`scripts/verify-case-execution.py`) before `qa` and `released` — green proves the suite passed, not that it was complete.
- **Dispatch gate (every pipeline agent, hook-enforced):** a PreToolUse hook on the Agent tool holds the whole sequence. adversarial-reviewer needs `GATE: 1|2|audit` — Gate 1 additionally needs `PRD: <key>` plus a recorded user confirmation (`advance-status.py confirm <key>`), Gate 2 needs the epic at `planned`, audit needs `released`. the engineer needs the epic on some board under `planning/boards/` **and** its source PRD Gate-1-approved (`advance-status.py gate1 <key> approved`) for a plan dispatch (`EPIC:` only); a build dispatch (also carrying `TICKET: E<n>-T<m>`) additionally needs the epic `plan-approved`/`building` plus the tests file, and moves the ticket to `building` in the same act. qa-engineer needs epic `qa`. product-manager (the entry point) is always allowed but logged. Dispatch prompts must carry `EPIC: E<n>` where applicable or they are rejected.
- **Spec-consistency hook (two-tier PRD alignment):** a PostToolUse hook fires on every edit to docs/PRD.md or planning/prds/*.md — it auto-logs the edit to the pipeline log **and to CHANGELOG.md** (one deduped line per document per day, zero agent tokens), then injects the reconciliation checklist (grep master + siblings for touched topics, verify referenced concepts exist in the master, ripple into the epic's feature board under planning/boards/). Token-deduped: the full checklist appears only on a document's first edit each day, a one-line reminder after. It also appends a ⚠ **staleness warning** when the edited PRD is already user-confirmed or Gate-1 approved — material changes then require re-confirmation/re-review. PRD alignment is checked at edit time, not discovered at Gate 1.
- **Document history lives in CHANGELOG.md, never in the PRDs.** PRDs are pure product specifications — no changelog sections, no version/last-updated headers, no pipeline annotations. Every change is recorded instead by `bash scripts/changelog.sh <actor> <scope> "<summary>"` (validated actor, ≤12-word summary, atomic append, newest-first under a local-date heading). An agent-written entry supersedes the hook's auto-logged placeholder for that document that day, so the log carries reasoning rather than bookkeeping.
- **Board creation:** `Write` on a board is denied only when the file already exists; a new feature board may be created directly, provided its epic starts at `Status: draft` and its tickets at `status: planned`. The same entry-state check an inserting `Edit` gets, applied to the whole file.
- **Bounce cap:** Gate-1 BLOCKED verdicts (`advance-status.py bounce <prd> "<reason>"`) and `failed-qa` are counted per artifact in planning/.state/bounces.json. Two bounces on the same artifact stop the pipeline — summarize the disagreement to the user; continue only with `--escalated` after their call.
- **Resume rule:** statuses advance only on verified evidence, so on any session resume anything at `building` is unverified — re-run `sensors.sh` and the relevant acceptance slice before treating it as done. Anything at/before `plan-approved` resumes from its documents alone.
- **Logging — two streams, both script-written, neither hand-edited:**
  - `planning/.state/pipeline.log` (machine stream, UTC): every pipeline event as `utc|actor|event|ref|note`. Transition, bounce, confirm, gate1, prd-edit, dispatch, deny, and sensor runs are logged automatically by the scripts and hooks; agents add only `report|verdict|gap|merge|note` via `bash scripts/plog.sh <actor> <event> <ref> "<note>"`, notes ≤10 words.
  - `CHANGELOG.md` (human stream, local dates): why documents changed, via `bash scripts/changelog.sh <actor> <scope> "<summary>"`, ≤12 words. The PRD hook writes a baseline line automatically so coverage never depends on an agent remembering.
  - The dispatch hook injects both templates into every gated subagent prompt, so agent files carry no logging prose.
- **Error handling fails closed:** an internal hook error denies the dispatch/edit rather than waving it through; board files and the bounce ledger are written atomically (temp + rename); `protect_board.py` guards the index and every `planning/boards/*.md` alike, matching on path shape so a new feature board is protected the moment it is created; a corrupt bounce ledger reads as cap-reached (loud stop), never a silent counter reset.

## Pipeline-compliance check (qa-engineer, every epic boundary)

The pipeline tests the product; this tests the pipeline. Six mechanical checks:
1. Every builder report names what it ran, and a `sensors|run|green` line sits in planning/.state/pipeline.log immediately before each `building->built` transition (the log is the auditable artefact; a pasted transcript is not).
2. Every status at/after `built` has matching sensor evidence (cross-check planning/.state/pipeline.log — transitions and sensor runs are logged there).
3. Every PRD edit in the epic has a corresponding CHANGELOG.md entry under that date (the hook auto-logs a baseline line, so a *missing* entry means the hook failed; a line still reading `hook · … · document updated` for a substantive change means the agent never recorded its reasoning).
4. planning/tests/<epic>.md predates the first builder dispatch (git log).
5. No merged commit touches files outside its ticket's declared scope (git log --stat vs the plan).
6. Every stop reached the owner: each `bounce`, `hold`, `hold-override`, and `failed-qa` line in the log has a later `orchestrator|report|<same ref>` line recording that the owner was told (`python3 scripts/owner-digest.py --audit <epic>` runs this check). The orchestrator is the one agent whose duties are otherwise prose — this is the mechanical check on its single-voice mandate: a stop the owner never heard about is a silence, and a silence is a process bug.
Failures are process bugs — log them in the escalation table below with the guide/sensor added to prevent recurrence.

## Project rules (the engineer reads this section; agent definitions stay portable)

- **Language/strictness:** Swift 6 with **strict concurrency checking** on;
  `swift build` runs with `-warnings-as-errors`; SwiftLint `--strict` and
  SwiftFormat (lint mode) are zero-tolerance gates. iOS 26 deployment target.
- **Layering and legal edges** (arch-check enforces direction):
  `Engine` and `Network` are **pure Swift — they import no UIKit, SwiftUI,
  ActivityKit or WidgetKit**, so the engine and router are testable headless.
  `App` (SwiftUI) depends on `Engine` + `Network`; the `LiveActivity` and
  `Intents` extensions depend on them too; **nothing in `Engine`/`Network`
  imports anything above it.** Failure output names the importing file, the
  imported file, and the violated edge.
- **State management:** SwiftUI with an observable store the build plan names;
  the trip engine is a plain Swift state machine driven by injected location/
  motion inputs (so it replays recorded logs headless). Chosen because it is
  harnessable — the wake-up logic is proven without a device.
- **Persistence:** saved places, recent trips and last-used defaults go through
  **one store** (SwiftData or a small JSON file). All such mutation flows
  through that single store — no second write path; screens never persist
  directly.
- **No backend, offline-first:** `network.json` is bundled and loaded at
  launch; the app works with no connectivity. The app makes no network
  call at all (PRD §7.7). **Unit tests never hit the network.** Location/motion data is
  never stored beyond the active trip.
- **Every screen implements all the states its spec names** (e.g. Home:
  detected-station / no-fix, empty saved, dimmed unreachable; Search: results,
  no-match, needs-transfer; Riding: underground/above-ground banners; plus any
  permission-denied banner a ticket names).
- **Accessibility is a gate, not a nicety:** VoiceOver labels on every
  icon-only control, never line-colour alone (code text always shown), Dynamic
  Type for body text, Reduce Motion respected — the PRD §6 requirements.
- **Coding standards: load them before any code activity** (writing, fixing,
  reviewing, auditing) via the `cook` skill (one-line summary of the task's
  stack + area); match the surrounding code. Hook-enforced: `require_cook.py`.
- **Comment for a non-technical reader** (the owner reads this code): every
  file opens with a plain-language `///` header; every logical block says what
  it accomplishes and why; never restate the syntax.

## Escalation rule (recurring mistakes become harness)

When the same mistake appears in more than one ticket, don't just fix the instances — add a guide (PRD clarification, plan template line) or a sensor (lint rule, structural check, test) that makes the third occurrence impossible, and **log it in the table below.**

| Date | Recurring mistake | Harness added |
|---|---|---|
| 2026-10-24 | Owner was told of a stop, but no `orchestrator\|report` line was written (E1b ×3: QA bounce, failed-qa, Gate 2 bounce) | `owner-digest.py --audit` at every QA verify; conductor writes the report line at each stop |
| 2026-10-26 | Commit guard refused routine unpending, once per new marker shape (Python `@pending`, Swift `, .pending`, Swift marker the formatter wrapped or re-wrapped) | `guard_commit_scope.py`: Python decorator line; Swift files compared with markers and layout erased, parked set must shrink; fixtures for each shape and each refusal |
| 2026-10-26 | A harness tool silently covered only the first stack it met (dependents.py: Dart only; case-execution: one language per epic; arch-check import read across lines) | Each tool now enumerates every stack present, with a mixed-stack fixture (`test_case_execution_python.py`, `test_swift_sensors.py`) |
| 2026-10-26 | A builder edited a file owned by another ticket (E1c-T4 → T0's `ScaffoldTests.swift`), disclosed but out of scope | None yet — QA's scope check caught it; promote to a commit-scope rule if it recurs |
| 2026-10-26 | Tooling mis-read the board or the log (`find_ticket` matched a `deps:` mention; a multi-line note split a log entry) | `find_ticket` matches the ticket's own line (`test_find_ticket.py`); every log writer collapses notes to one line |

## Harnessability choices already made (for the record)

[Record here the stack and architecture choices you made *because they are
harnessable* — static types as a free per-ticket sensor, a single persistence
gateway, one mutation path, testable-off-device state management — each with
the reason and where it can be revisited.]

## Pipeline pulse (stall sensor)

`python3 scripts/pipeline-pulse.py check` — exits 1 and names the item when
agent-actionable work is idle: an undispatched handoff (a verdict/report in
`pipeline.log` with no later dispatch line, older than 5 minutes), or any
agent-actionable `status.py` block (READY TO DISPATCH, STALLED, FINISHED WORK
AWAITING COLLECTION, RELEASED BUT NOT ON `main`). Owner-actionable blocks
(confirmations, holds, deferrals) never trip it. `snooze <min> "why"` records
an intentional idle. **Discipline that makes it trustworthy: every dispatch —
including SendMessage resumes — writes a `|<agent>|dispatch|` line to
`pipeline.log`; the sensor treats an unlogged dispatch as a dropped baton.**
The orchestrator runs `check` at every wake. Escalation mechanisms (launchd
notification timer, session Stop hook) are owner-authorized separately.
