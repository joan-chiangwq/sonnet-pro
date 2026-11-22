---
name: android
description: Android app standards — Kotlin language correctness, Jetpack Compose UI and state, lifecycle and coroutines, local data (Room, DataStore), permissions and privacy, and testing. Kit-local, short by design; no refs yet.
metadata:
  targets: "Kotlin 2.x · Jetpack Compose (BOM) · Android 15+ target SDK"
  last_reviewed: 2026-11-23
  triggers:
    files:
      - '**/*.kt'
      - '**/*.kts'
      - '**/AndroidManifest.xml'
    keywords:
      - android
      - kotlin
      - compose
      - jetpack
      - viewmodel
      - room
      - datastore
      - coroutine
      - gradle
---

# Android Standards

Scope: native Android apps in Kotlin with Jetpack Compose. Universal rules live in `global/`.

## P0 — Kotlin Correctness

- No `!!` in production paths; use `?:`, `requireNotNull(x) { "why" }`, or a guard `return`.
- Prefer `val` and immutable collections; expose `List`, never `MutableList`, from a class.
- Model fixed states with `sealed interface` + `data class` / `data object`; make `when` exhaustive (no `else` on sealed types).
- Errors: return a typed result for expected failures; throw only for bugs. Never catch `CancellationException` without rethrowing.

## P0 — Coroutines & Lifecycle

- Launch only in an owning scope: `viewModelScope`, `lifecycleScope`, or a scope you cancel. No `GlobalScope`.
- Main thread never blocks: disk, network and database work runs on `Dispatchers.IO` (injected, so tests can swap it).
- Collect flows in UI with `collectAsStateWithLifecycle()`; screen state survives rotation in a `ViewModel` (or `rememberSaveable` for small UI state).

## P0 — Compose UI

- Unidirectional data flow: the ViewModel exposes one `StateFlow<UiState>`; composables receive state and emit events as lambdas. Composables never hold business rules.
- Composables are side-effect free; effects go in `LaunchedEffect` / `DisposableEffect` with correct keys.
- Hoist state to the lowest common owner; stateless composables take `modifier: Modifier = Modifier` as the first optional parameter.
- Every interactive element has a content description or visible label, a 48dp touch target, and works with TalkBack; text uses `sp` and respects font scaling.
- Use Material 3 theme tokens (`MaterialTheme.colorScheme`, `typography`), never hard-coded colours; support dark theme.

## P0 — Data, Privacy & Permissions

- Local data: Room for records, DataStore for settings. Never `SharedPreferences` for new code; never write on the main thread.
- Every save completes before the UI confirms it; schema changes ship with a Room migration (no destructive fallback on user data).
- Secrets and tokens go in the Android Keystore / EncryptedFile, never in code, prefs or logs.
- Ask for a runtime permission only at the moment it's needed, explain why, and handle denial gracefully. Declare only permissions the app uses.

## P0 — Testing

- Business rules live in a plain Kotlin module with JUnit tests that run without a device.
- ViewModels are tested with `kotlinx-coroutines-test` (`runTest`, a test dispatcher) and fake repositories, not mocks of Android classes.

## Anti-Patterns

- Business logic inside `@Composable` functions or Activities.
- `runBlocking` in app code; `Thread.sleep` in tests.
- Passing `Context` or `View` into a ViewModel (leaks); use the application context through injection when unavoidable.
- `LiveData` or XML layouts in new Compose code without a reason.
- Version numbers scattered across build files instead of `gradle/libs.versions.toml`.

## References

None yet — this shelf is intentionally one file.
