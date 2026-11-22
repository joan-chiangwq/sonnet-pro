## Swift

# Swift Standards

Target: Swift 6.2+ in Swift 6 language mode, built with Xcode 27 (Swift 6.4 features flagged where used). Default load: this file only.

Swift owns language-level correctness only: optionals, errors, concurrency, value/reference types, protocols, generics, ARC, naming, access control. Scenes, SwiftUI architecture, sandboxing, distribution, persistence, localization → `standards/ios/` or `standards/macos/`; universal rules → `standards/global/`.

**Scope:** full force for new targets. In existing code, match conventions; propose migrations (language mode, `ObservableObject` → `@Observable`, deployment targets, dependency swaps) as separate tasks.

## Priority: P0 — Language Correctness

### Language Mode, Isolation & Concurrency

- New targets: Swift 6 language mode. Apps default to `MainActor` isolation; library/domain packages stay `nonisolated`. Check the module's default before reasoning about a bare declaration.
- Structured concurrency first. Every unstructured `Task {}` has a cancelling owner; `Task.detached` almost never.
- CPU-heavy work is `@concurrent`; under Approachable Concurrency `nonisolated async` runs on the caller's actor.
- Re-validate actor state after every `await`. Small sync critical sections use `Mutex` or `OSAllocatedUnfairLock`, not an actor.
- `@unchecked Sendable` / `nonisolated(unsafe)` only with a lock and a justification comment. Continuations resume exactly once.
- No GCD or Combine as architecture — the only allowed uses are the exception list in `refs/concurrency.md`.

Full rules, Swift 6.4 additions → `refs/concurrency.md`.

### Availability
- Gate every API newer than the deployment target with `if #available` / `@available` and a real fallback. Never raise the target to dodge a check.

### Optionals
- Never force-unwrap (`!`) or force-cast (`as!`) in production paths. For a true non-nil invariant, use `guard let x else { preconditionFailure("why") }`.
- No implicitly unwrapped optionals (`T!`) in new pure-Swift code; only `@IBOutlet` and Obj-C bridging.
- `guard let` for early exit; `if let` for genuine branching; use shorthand (`if let user`).
- Prefer `??` and optional chaining over `if x != nil` then `x!`.
- Return empty collections, not optionals, unless nil is meaningful.

### Error Handling
- Untyped `throws` is the default. Typed throws (`throws(E)`) only for closed error domains in libraries, generic error propagation (a typed alternative to `rethrows`), and measured hot paths — typed errors become breaking changes.
- Never `try!` outside tests. `try?` only when nil is acceptable, never to discard an error that matters. Throw; don't return `nil` for failure.
- `Result` only for storing an error or crossing a non-throwing boundary, not instead of `throws`.
- Domain errors are enums/structs with associated values; user-facing ones are `LocalizedError`.
- Use `defer` for cleanup that must run on every exit path, including thrown errors. `defer` for cleanup that must run on every exit path.

### Value Types First
- Default to `struct`/`enum`; `class` only for identity, shared mutable state, deinit-based lifetime, or framework/Obj-C interop.
- `final` classes unless subclassing is designed. Prefer `let` over `var`.
- A struct holding a class reference does not have value semantics — enforce COW or don't pretend. COW mechanics → `refs/performance.md`.

### Memory Management

P0 rules → `refs/memory-management.md` (delegates, closures, timers, tasks).

### Protocols & Generics
- Prefer concrete types → `some` → `any`. Never `any` where `some` compiles.
- Constrain generics tightly (`<T: Equatable>`); never an unconstrained `<T>` that force-casts.
- Don't extract a protocol until there are ≥2 real conformers or a genuine test seam; struct-of-closures dependencies are a valid alternative.
- Protocol-extension methods that aren't requirements dispatch statically; declare customization points as requirements.

### Enums & Type Safety
- Switch exhaustively over your own enums — avoid `default` so the compiler flags new cases; `@unknown default` for non-frozen SDK enums.
- No stringly-typed APIs (use enums, `Notification.Name`, key paths); no `Any`/`AnyObject` across module boundaries.
- Codable: never force-decode data crossing a trust boundary (network, user files, IPC). Rest → `refs/language-conventions.md`.

### Access Control
- Least access first: `private` → `internal` → `package` → `public`/`open` (`open` only when external subclassing is a supported contract).
- `private(set)` for externally-read-only state. Avoid `fileprivate`.
- Library code: explicit access modifier and `///` doc on every public declaration.

## Priority: P1 — Style & Conventions

P1 rules → `refs/language-conventions.md` (authoring APIs, naming/structure/style).

## Anti-Patterns

- Blanket `[weak self]`, or missing it on stored/long-running closures; `unowned(unsafe)` ever
- God singletons (`Shared.instance`): inject; `static let shared` only for stateless system facades (`URLSession.shared`)
- `NotificationCenter` as an app-internal event bus; `print()`/`NSLog` in production (use `os.Logger`)

## References

Load only what the task requires:
- [concurrency](refs/concurrency.md) — P0 isolation, Swift 6 migration, actors, Sendable
- [memory-management](refs/memory-management.md) — P0 ARC, retain cycles
- [language-conventions](refs/language-conventions.md) — P1 naming, style, Codable
- [testing](refs/testing.md) — Swift Testing, XCTest
- [tooling](refs/tooling.md) — SwiftLint, swift-format, SPM, CI
- [performance](refs/performance.md) — existentials, ARC traffic, COW
- [interop](refs/interop.md) — C/Obj-C/CF, pointers, KVO

---

## Swift — Testing

# Swift Testing

## Swift Testing vs XCTest

| | Swift Testing | XCTest |
|---|---|---|
| Import | `import Testing` | `import XCTest` |
| Test declaration | `@Test` function (any name, any file) | `func test...()` inside an `XCTestCase` subclass |
| Assertions | `#expect(...)`, `#require(...)` | `XCTAssert...` family |
| Grouping | `@Suite` (struct/class/actor) | `XCTestCase` subclass |
| Parameterized tests | Native (`@Test(arguments:)`) | Manual loops or third-party helpers |
| Parallel execution | Default | Opt-in, coarser-grained |
| UI testing (`XCUIApplication`) | Not supported | Required |
| Performance testing (`measure { }`, `XCTMetric`) | Not supported | Required |
| Availability | Swift 6 toolchain / Xcode 16+ | All Xcode versions |

- Both frameworks can live in the same test target; `swift test` and Xcode run and merge results from both. Incremental adoption is practical — no forced big-bang migration.
- Cross-framework assertions (ST-0021, Swift 6.4 / Xcode 27): `XCTAssert…` inside `@Test` and `#expect` inside `XCTestCase` are reported, and Xcode 27 enables interop by default. Set the mode to `complete` or `strict` (Test Plan setting; `SWIFT_TESTING_XCTEST_INTEROP_MODE` for `swift test`) so cross-framework failures fail the test instead of logging a warning. Still convert assertions to the host framework as you touch a file.
- **Use Swift Testing for new code**: unit tests, integration tests, async tests, parameterized tests.
- **Keep XCTest** for: UI automation (`XCUIApplication`/`XCUIElement`), performance tests (`measure { }`, `XCTMetric`), and existing large XCTest suites where the migration cost isn't currently justified. Also reach for XCTest where a third-party CI/coverage/report integration is only wired up for `XCTestCase` until it catches up.

## `@Test` and `@Suite`

```swift
import Testing

@Suite("User repository")
struct UserRepositoryTests {
    @Test("returns nil when user not found")
    func userNotFound() async throws {
        let repo = UserRepository(dataSource: MockDataSource())
        #expect(await repo.getUser(id: "missing") == nil)
    }
}
```
- `@Test` functions don't need a `test` name prefix and aren't required to live in a type — a free function annotated `@Test` is a valid test.
- `@Suite` types can be a `struct`, `class`, or `actor`; a fresh instance is created per test by default (matching XCTest's per-test isolation), so shared mutable fixtures need explicit lifetime management (`init`, plus `deinit` in a `class`/`actor` suite, or a shared fixture you deliberately opt into).
- Traits customize behavior: `.tags(_:)`, `.enabled(if:)`, `.disabled(_:)`, `.timeLimit(_:)`, `.bug(_:)`.

## `#expect` and `#require`

- `#expect(condition)` records a failure but **continues** the test — use for assertions where you want to see multiple failures in one run.
- `#require(expression)` **stops** the test immediately on failure — use for preconditions the rest of the test depends on (typically unwrapping an optional):
```swift
@Test func videoHasMetadata() async throws {
    let video = try #require(await library.video(named: "Beach"))
    #expect(video.duration > 0)
}
```
- `#expect(throws:)` / `#require(throws:)` assert that an expression throws (optionally, a specific error type):
```swift
#expect(throws: ValidationError.self) {
    try validate(input: "")
}
```
- Exit tests (`#expect(processExitsWith:)`) cover `fatalError`/`precondition` paths that would otherwise crash the runner.

## Parameterized Tests

```swift
@Test("Valid emails pass validation", arguments: [
    "user@example.com",
    "a.b+c@sub.example.co",
])
func validEmail(_ address: String) throws {
    #expect(try EmailValidator.isValid(address))
}
```
- Each argument produces an independently reported, independently parallelizable test case — failures identify exactly which input failed, unlike a hand-rolled `for` loop inside a single XCTest method.
- Supports zipped/cross-producted argument collections for multi-parameter cases (`arguments: names, ages`). Use `zip` to pair inputs — passing two bare collections cross-products them, which is rarely what you want.

## Async & Concurrency

- `@Test` functions can be `async throws` directly — no `XCTestExpectation`/`waitForExpectations` ceremony.
- Callback/event assertions use `confirmation()` instead of `XCTestExpectation`; the event must fire before the closure returns:
```swift
await confirmation("saves once", expectedCount: 1) { saved in
    store.onSave = { saved() }
    await store.save(item)
}
```
- Tests run in parallel by default (in-process, across suites); apply `.serialized` to a `@Suite` (or a parameterized `@Test`) when shared mutable state (a shared database, a singleton) makes parallel execution unsafe, rather than disabling parallelism project-wide. `.serialized` applies recursively to everything nested in that suite. Treat it as an escape hatch, not a default.

## Mocking via Protocols & Dependency Injection

- Depend on protocols at architectural seams (network client, persistence, current date) and inject a fake conforming implementation in tests — constructor injection over a shared/singleton default. Never name a seam `Clock` — it shadows the stdlib `Clock` protocol used for sleeping/timeouts (see `refs/concurrency.md`).
```swift
protocol DateProvider: Sendable {
    func now() -> Date
}

struct SystemDateProvider: DateProvider { func now() -> Date { Date() } }

struct FixedDateProvider: DateProvider {
    let fixedDate: Date
    func now() -> Date { fixedDate }
}
```
- Prefer hand-written fakes/stubs (or a struct-of-closures) over a mocking framework with runtime interception — Swift's `final`-by-default classes and value types make protocol-based fakes the idiomatic default. If the codebase already generates mocks, follow it.
- For `async` dependencies, make the protocol's methods `async throws` so both the real and fake implementations share the same call shape at use sites.

## Snapshot & Coverage

- Snapshot testing (e.g. swift-snapshot-testing): set record mode to `.never` on CI so a missing reference fails instead of silently re-recording; pin the OS/environment that generates references.
- Coverage: aim 70–90% on logic modules, measured per module; gate PRs on **no-drop**, not an absolute number.

## Migration Guidance (XCTest → Swift Testing)

- Migrate leaf/unit-test files first; leave UI and performance test targets on XCTest.
- Mechanical mappings: `XCTAssertEqual(a, b)` → `#expect(a == b)`; `XCTAssertNil(x)` → `#expect(x == nil)`; `XCTAssertThrowsError` → `#expect(throws:)`; `XCTUnwrap` → `#require`; `setUp()` → the suite's `init()`; `tearDown()` → `deinit` only when the suite is a `class` or `actor` (a `struct` suite has no `deinit` — use a scoped helper or a test-scoping trait).
- Don't migrate a suite purely for the sake of migrating — prioritize suites that would actually benefit from parameterization or parallelism.

## Anti-Patterns

- Writing new unit tests in XCTest when Swift Testing is available and nothing UI/performance-specific is required
- Hand-rolled `for` loops over test cases inside one XCTest method instead of `@Test(arguments:)` parameterization
- `#expect` used for a precondition the rest of the test depends on (should be `#require`, so failure stops the test instead of cascading into unrelated failures)
- Shared mutable fixture state across parallel `@Test` cases without `.serialized`
- Mocking frameworks that rely on runtime method swizzling instead of protocol-based fakes
- Migrating XCTest UI/performance test targets to Swift Testing (unsupported)
- Snapshot suites left in auto-record mode on CI

---

## Swift — Tooling

# Swift Tooling

## SwiftLint

- Config: `.swiftlint.yml` at the project root.
- Opt in: `force_unwrapping`, `implicitly_unwrapped_optional`, `weak_delegate`, `empty_count`, `first_where`, `contains_over_filter_count`, `fatal_error_message`, `unused_import`, `trailing_comma`. Disable `todo`. Line length warn 120 / error 200; cyclomatic complexity warn 15 / error 25.
- `force_cast` and `force_try` are on by default; `force_unwrapping` is opt-in — enable it, given this domain's stance on `!`.
- Analyzer rules (`unused_import`, `unused_declaration`) need the compiler log: run `swiftlint analyze` in CI, not the plain lint pass.
- CI: `swiftlint --strict`. Local: plain `swiftlint` plus a pre-commit hook on staged files.
- Review the diff after `swiftlint --fix` before committing.
- Every `// swiftlint:disable` (line or block) carries a comment saying why.

## swift-format

- Bundled with the toolchain since Xcode 16 / Swift 6: `swift format` (with a space) on the command line, or Editor → Structure → Format File with swift-format. The standalone binary is `swift-format`.
- Not run on save or build by default; wire it up explicitly (build phase, pre-commit hook, editor extension). Run it before the linter.
- Config: `.swift-format` (JSON) at the project root. `swift format lint` checks (`--strict`/`-s` fails on warnings); `swift format format -i` formats in place.
- Pick one formatting source of truth (typically swift-format). Use SwiftLint for what swift-format lacks: force-unwrap/cast detection, complexity, custom rules.

## Swift Package Manager

- Manifest shape: `// swift-tools-version: 6.0`, `platforms: [.iOS(.v17), .macOS(.v14)]`, `.package(url: "https://github.com/apple/swift-collections.git", .upToNextMajor(from: "1.1.0"))`.
- Commit `Package.resolved`. Prefer `.upToNextMajor(from:)` for version requirements — accepts backward-compatible fixes/features, blocks breaking major bumps. This is the recommended default. Apps may pin tighter (`upToNextMinor`/`exact`); libraries expose ranges.
- Use `.exact(_:)` only to pin around a known-bad version or reproduce a specific bug report.
- Never ship a package with a `.branch(_:)`/commit-based dependency — SwiftPM disallows it under a version-pinned parent and it breaks reproducible builds. Branch deps are for local multi-package development only; remove before tagging a release.
- Wrap third-party dependencies behind your own module. Prefer packages with privacy manifests and signing.
- `swift-tools-version` is the minimum toolchain to parse the manifest, not the language mode. Set the mode explicitly per target: `swiftSettings: [.swiftLanguageMode(.v6)]`.
- Upcoming-feature flags per target for incremental migration: `.enableUpcomingFeature("ExistentialAny")`, `"StrictConcurrency"` (pre-6.0 tools), `"NonisolatedNonsendingByDefault"` (6.2+ Approachable Concurrency).

## Xcode Build Settings

- **Swift Language Version**: set to 6 deliberately per target.
- **Strict Concurrency Checking** (Swift 5 mode only): use Complete as the migration target before switching to Swift 6 mode.
- **Default Actor Isolation** (Xcode 26 / Swift 6.2+): `MainActor` or `nonisolated`. Know the project's setting before reasoning about a bare declaration (`refs/concurrency.md`).
- **Treat Warnings as Errors**: on in CI at minimum.
- Keep `#if DEBUG` conditional compilation minimal and centralized — scattered debug-only branches rot because release builds and CI rarely exercise them.
- `os.Logger`: one static logger per category, shared app subsystem. Interpolation is private by default; mark `.public` only when provably non-sensitive.

## CI Considerations

- Pin the Xcode version explicitly (`DEVELOPER_DIR` / `xcode-select` / an `xcodebuild -version` check); never trust "latest" on `macos-latest` or any runner image.
- `swift test` for pure packages; `xcodebuild test -scheme ... -destination ...` for app targets needing a simulator.
- Cache `.build` and `~/.cache/org.swift.swiftpm` between runs, keyed on the `Package.resolved` hash.
- Order, fail fast: lint (`swiftlint --strict` / `swift format lint`), build, unit/Swift Testing, then UI/XCTest last or on a separate runner.
- Multi-platform packages: matrix the destinations; one platform build does not prove portability.

---

## Swift — Concurrency

# Swift Concurrency

Targets Swift 6.2+ in Swift 6 language mode. Swift 6.4 (Sept 2026, Xcode 27) features are flagged inline.

## Core Rules (P0)

### Language Mode & Isolation Defaults
- New app/executable targets: Swift 6 language mode + Approachable Concurrency + default `MainActor` isolation. The latter two are Xcode template defaults; set `SWIFT_VERSION` to 6 explicitly. Single-threaded by default; move work off-main explicitly.
- Library/package targets: Swift 6 mode with `nonisolated` default isolation — never MainActor-bind a networking or domain package.
- Know which default a module uses before reasoning about a bare declaration's isolation. Xcode: **Default Actor Isolation** build setting. SwiftPM (tools 6.2+): `swiftSettings: [.defaultIsolation(MainActor.self)]` or `.defaultIsolation(nil)`; omitted = nonisolated.
- Migrate existing modules one at a time (strict checking minimal → targeted → complete), leaf modules first. `@preconcurrency import` is a temporary bridge — it silences, it doesn't fix.

### Tasks & Cancellation
- Prefer structured concurrency: `async let` for a fixed few parallel ops, `TaskGroup` for dynamic fan-out. Unstructured `Task {}` needs an owner and a cancellation story; `Task.detached` almost never (only to escape actor context, priority, and task-locals at once).
- Mark CPU-heavy functions `@concurrent` to hop off the caller's actor; under Approachable Concurrency, `nonisolated async` runs on the caller's actor (`nonisolated(nonsending)`).
- Cancellation is cooperative: long loops call `try Task.checkCancellation()`; in SwiftUI prefer `.task {}` (auto-cancelled) over stored handles. A stored `Task` handle is cancelled explicitly in teardown.
- Swift 6.4: `withTaskCancellationShield { }` (SE-0504) runs must-finish cleanup as if the task were not cancelled. It needs the new runtime (no back-deployment) — gate with `#available`.
- Swift 6.4: `defer` may `await` inside async functions (SE-0493) — use it for async teardown instead of duplicating cleanup on every exit path.

### Shared State
- Don't reach for `actor` by default — most state belongs on `@MainActor` or in value types. When state is genuinely shared and mutated across suspending contexts, an `actor` is the standard tool.
- Small synchronous critical sections: `Mutex` (Synchronization, macOS 15+) or `OSAllocatedUnfairLock` (macOS 13+) — pick per deployment target. Never raw `os_unfair_lock` from Swift (address instability).
- Actor reentrancy: state can change across every `await` — re-validate invariants after suspension; never split check-and-mutate across a suspension point.
- Make types `Sendable` by design. `public` library types must declare it (implicit conformance stops at module boundaries except `@frozen`). `@unchecked Sendable` and `nonisolated(unsafe)` require an internal `Mutex`/lock plus a justification comment.
- `sending` (SE-0430) hands a non-`Sendable` value with no other owners across an isolation boundary without making the type `Sendable`.
- Continuations resume exactly once on every path; use the `withChecked…Continuation` variants; never store a continuation beyond its scope.
- `deinit` is nonisolated — never touch isolated state there; use `isolated deinit` where available, or an explicit `invalidate()` called before release.

### GCD & Combine — the single exception list
No GCD or Combine as concurrency architecture: no `DispatchQueue.main.async` in async contexts (use isolation / `MainActor.run`), no semaphores bridging sync→async, no queues guarding state, no new Combine pipelines. Platform refs (`standards/macos/`) defer to this list. Allowed only for:
1. Next-runloop-tick deferral (`DispatchQueue.main.async`) in synchronous AppKit/UIKit paths.
2. Callback- or queue-based APIs that require a `DispatchQueue` parameter (AVFoundation delegates, `Network.framework`, C libraries) — wrap at the boundary with a continuation or `AsyncStream`.
3. Existing Combine code: keep it, bridge out with `.values`; never mix Combine and `await` in one flow.
4. Framework APIs that only vend publishers — bridge with `.values` immediately.

New code uses `AsyncSequence`/`AsyncStream` + Observation. Timers: `Task` + `Task.sleep(for:)` or `clock.sleep`, or a tolerance-set `Timer`. Notifications: `NotificationCenter.default.notifications(named:)`. Debounce/throttle/merge: swift-async-algorithms, not Combine.

## Default MainActor Isolation & Conformances

- Under default `MainActor` isolation, `nonisolated` **synchronous** functions behave as before; `nonisolated` **async** functions run on the caller's actor unless marked `@concurrent`.
- Isolated conformances (SE-0470, Swift 6.2): a `@MainActor` type can satisfy a nonisolated protocol with `extension Model: @MainActor Equatable { … }`. The conformance is usable only on the main actor, and never where the generic signature requires `Sendable`/`SendableMetatype`.
- Enable the `InferIsolatedConformances` upcoming feature in MainActor-default modules so conformances inherit the type's isolation. Mark a conformance `nonisolated P` when it must be used off-main (e.g. `Codable` decoded in a background task).

## Actor Reentrancy

```swift
actor Account {
    var balance = 100

    // BUG: two concurrent withdrawals can both pass the guard
    func withdraw(_ amount: Int) async throws {
        guard balance >= amount else { throw AccountError.insufficientFunds }
        await auditLog.record(amount)   // suspension point — reentrancy window
        balance -= amount               // stale check by the time we get here
    }
}
```
Fix: mutate before the `await`, or re-validate the guard after resuming.

## Sendable Details

- Implicit conformance: `struct`/`enum` whose stored properties are all `Sendable`; a `final class` with only `let` `Sendable` properties.
- `@unchecked Sendable` — only for a type made thread-safe with a `Mutex`/`OSAllocatedUnfairLock`. Comment *how* it is safe. Prefer `Mutex` or an `actor` in new code.
- `@Sendable` closures are required for closures stored or run concurrently past the current isolation domain.

## Structured Concurrency

```swift
async let profile = fetchProfile(id)
async let posts = fetchPosts(id)
return try await Profile(info: profile, posts: posts)
```
An un-awaited `async let` is implicitly cancelled and awaited at scope exit.

```swift
try await withThrowingTaskGroup(of: Post.self) { group in
    for id in postIDs { group.addTask { try await fetchPost(id) } }
    return try await group.reduce(into: []) { $0.append($1) }
}
```
Never let the group escape its closure. Parent cancellation propagates to children.

## AsyncSequence / AsyncStream / Observations

```swift
let (stream, continuation) = AsyncStream.makeStream(of: LocationUpdate.self,
                                                    bufferingPolicy: .bufferingNewest(10))
locationManager.onUpdate = { continuation.yield($0) }
locationManager.onStop = { continuation.finish() }
```
- Set a buffering policy for a producer that can outpace its consumer; the default is unbounded.
- Always `finish()` the continuation — an unfinished stream suspends its consumer forever.
- `Observations { model.value }` (Observation, macOS 26+/iOS 26+) is an `AsyncSequence` of an `@Observable` value's changes; synchronous changes coalesce into one emission. Prefer it over hand-rolled `withObservationTracking` loops on a 26+ floor.

## Migrating Completion-Handler Code

```swift
func fetchUser(id: String) async throws -> User {
    try await withCheckedThrowingContinuation { continuation in
        legacyAPI.fetchUser(id: id) { user, error in
            if let error { continuation.resume(throwing: error) }
            else if let user { continuation.resume(returning: user) }
            else { continuation.resume(throwing: LegacyError.noResult) }
        }
    }
}
```
- Audit every early `return` in the callback for a missed resume. Don't wrap APIs that already have an `async` overload.

## Language Mode Migration (Swift 5 → 6)

| Level | Behavior |
|---|---|
| Minimal | `Sendable` checked only where explicitly requested |
| Targeted | `Sendable` + isolation checked where code already adopted concurrency |
| Complete | Checked everywhere; Swift 6 mode = Complete as **errors** |

- Xcode: **Swift Language Version** → 6, or **Strict Concurrency Checking** → Complete first. SwiftPM: per-target `swiftSettings: [.swiftLanguageMode(.v6)]`.
- `@preconcurrency` on your own declarations keeps Swift-5-mode clients compiling while you enforce Swift 6 internally.

## Testing Async Code

- Inject a `Clock` (stdlib protocol, e.g. `any Clock<Duration>` / `some Clock<Duration>`) instead of calling `Task.sleep` or reading wall time directly. Test clocks such as `ImmediateClock`/`TestClock` come from the third-party swift-clocks package — use them only if it is already a dependency. Wall-time reads use a separate seam (see `refs/testing.md`).
- Test cancellation explicitly: start the work, cancel it, assert the cancellation path ran.
- Run the concurrency suite under Thread Sanitizer in CI.

## Anti-Patterns

- `Task { }` in synchronous code purely to silence an isolation error
- `Task.detached` as the default; discarding a handle for work that must be cancellable
- Blocking a task with a semaphore, lock wait, or `Thread.sleep` — starves the cooperative pool
- Assuming state is unchanged after an `await` (reentrancy)
- `@unchecked Sendable` without a lock; raw `os_unfair_lock` in Swift
- Continuation resumed zero times or twice; `AsyncStream` never finished or unbounded for a fast producer
- Touching isolated state from `deinit`
- GCD or Combine outside the exception list; `DispatchQueue.main.async` and `@MainActor` as competing ways to reach main
- Isolated conformance used where `Sendable` is required, or a MainActor-default conformance needed off-main without `nonisolated`

---

## Swift — Performance

# Swift Performance

Reach for this only after a profiler says a path is hot. Measure first — most of these tradeoffs are invisible outside tight loops, and premature application hurts readability for no gain.

## Dispatch & Boxing

- **Existentials (`any`) box and dynamically dispatch.** In a hot path, an `any Protocol` value allocates a box and calls through a witness table; a generic (`some`/`<T: P>`) is specialized and statically dispatched. Prefer generics on hot APIs; reserve `any` for genuine heterogeneous storage.
- Use **primary associated types** (`some Collection<Element>`) so the compiler keeps the concrete type and can specialize.
- **`final` / `private` enable devirtualization.** A non-`final` class method is called through the class's vtable; marking the class or method `final` (or `private`, which is implicitly final within the file) lets the optimizer inline the call. Mark classes `final` by default.
- Whole-module optimization (`-O` + WMO, the Release default) is what makes cross-file devirtualization and specialization possible — Debug builds keep it off for incremental speed, so don't benchmark in Debug.

## ARC Traffic

- Every strong-reference copy in a tight loop is a `retain`/`release` pair — real, if small, cost. In a measured hotspot, prefer value types (no ARC), hoist a class reference out of the loop, or use `borrowing`/`consuming` parameter ownership (where available) to avoid redundant retains.
- Passing a class instance across many calls churns ARC; a `struct` of the fields you actually need does not.

## Strings & Collections

- Stdlib collections (`Array`, `Dictionary`, `Set`, `String`) are copy-on-write — assignment is a cheap pointer copy, duplicated only on the next mutation of a shared buffer. Don't hand-roll defensive copies of them "to be safe"; implement custom COW (private reference backing + `isKnownUniquelyReferenced`) only for a large custom buffer where copy cost is measured to matter.
- `String.count` is **O(n)** (it counts grapheme clusters) — never call it repeatedly in a loop or use it for a fast emptiness check; use `isEmpty`. Avoid repeated index arithmetic; iterate with the view you need (`.utf8` for byte-level parsing).
- Reserve capacity (`reserveCapacity(_:)`) before a known-size append loop to avoid repeated reallocation.
- Fixed-size buffers: `InlineArray<N, T>` (Swift 6.2, shorthand `[N of T]`) stores elements inline with no heap allocation — use it for small fixed-count hot-path storage instead of `Array`. It is not copy-on-write; large ones copy eagerly. Check its availability annotation against the deployment target.
- Read contiguous memory through `Span`/`RawSpan` (Swift 6.2) instead of `withUnsafeBufferPointer` — same speed, bounds and lifetime checked at compile time. Swift 6.4 adds a safe `RawSpan` loading API (SE-0525).
- Use `NSCache` (bounded, memory-pressure-aware) for caches instead of an unbounded `Dictionary` that grows until the app is killed.

## Build-Time Hygiene

- The type checker can explode on large literals and long operator chains. Enable `-warn-long-expression-type-checking=<ms>` and `-warn-long-function-bodies=<ms>` to surface offenders.
- Fixes: split a complex expression into intermediate `let`s, and add explicit types to big collection/dictionary literals so the checker doesn't infer across the whole expression.

## Measuring: Instruments & Field Metrics

- **Time Profiler** for CPU hotspots; **Hangs** / **Hitches** for main-thread stalls and dropped frames (see also `standards/macos/refs/performance-accessibility.md` for the platform-level beachball workflow).
- Instrument your own intervals with **`OSSignposter`** — begin/end signposts show up as named regions in Instruments, far more useful than eyeballing the call tree.
- **MetricKit** (`MXMetricManager`) delivers aggregated CPU, memory, hang, and launch metrics from real user devices — wire it up so you learn about field regressions you can't reproduce locally.
- Automate **dSYM upload** in CI so field crash/metric reports symbolicate.

## Anti-Patterns

- Optimizing without a profiler pointing at the line
- `any` in a hot path where `some`/generics would specialize
- Non-`final` classes on a hot dispatch path
- `String.count` for emptiness or inside a loop
- Unbounded `Dictionary` used as a cache
- Benchmarking in Debug (no WMO), then trusting the numbers
- Giant type-inferred literals that blow up compile time
- Unsafe pointers in new code where `Span` expresses the same access

---

## Architecture

# Architecture

## Component & State Structure

- One component per file. No cross-concern mixing in a single component.
- Keep state as local as possible. Lift only when two or more components need the same state.
- Extract business logic from components into hooks or services. Components describe UI, not decisions.
- No business logic leaked from backend services into frontend components — the UI renders results, it does not re-derive them.

## Detecting Structural Duplication

Search for split sources of truth before refactoring:

```bash
# Find versioned or legacy service duplicates
find . -name "*.ts" | grep -E "(Service|Repository)(New|V2|Legacy|Old)"
# Check for parallel directory trees
ls src/  # compare against any /v1, /v2, or /Refactor directories
```

Signs of duplication: `UserService.ts` and `UserServiceNew.ts` both exist; a `/v1` and `/v2` folder with overlapping entities; a "Refactor" folder with active usage.

## Detecting Logic Leakage

Business logic in the wrong layer is the most common structural finding.

**Web (React/Next.js)**
```bash
# If hook count in components/ is >20x the hooks/ folder, architecture is monolithic
grep -rE "useEffect|useState|useMemo" components --include="*.tsx" | wc -l
```

**Mobile (Flutter)**
```bash
# I/O or state mutation in build() is high debt
grep -rE "http\.|dio\.|socket\." lib/widgets --include="*.dart" | wc -l
```

**Backend (NestJS)**
```bash
# Controllers must only parse requests and format responses — not touch the DB
grep -rE "Repository\.|Query\.|db\." src/controllers --include="*.ts" | wc -l
```

## Identifying Monoliths

| Layer | Medium | Critical |
| --- | --- | --- |
| UI component | > 500 lines | > 1,000 lines |
| Backend service | > 1,000 lines | > 1,500 lines ("God Class") |
| Resource / constants file | > 1,000 lines | Requires granulation |

## Remediation Patterns

| Finding | Immediate action | Long-term fix |
| --- | --- | --- |
| Monolith file | Extract helpers to private methods or utilities | Break into smaller, atomic modules |
| Logic leakage (web) | Extract complex hooks into `useFeatureLogic` | Move all business decisions to hooks or services |
| Logic leakage (mobile) | Move logic to BLoC, Provider, or a Service class | Enforce layer boundaries in code review |
| God service (backend) | Identify the distinct sub-domains it handles | Split into `UserAuthService`, `UserProfileService`, etc. |
| DB leakage into domain | Wrap ORM calls in a repository | Keep domain entities agnostic of persistence drivers |
| Structural duplication | Mark legacy version `@deprecated` | Migrate all usage to the standard version, then delete |

## Layer Violation Scoring (for audits)

- Business logic in UI or controller layer: severe
- Structural fragmentation (parallel entity definitions): moderate
- Monolith unit > 1,000 lines: moderate