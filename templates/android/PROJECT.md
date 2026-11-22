## Defaults chosen for the owner (android)
- Kotlin with Jetpack Compose (`app/`) on a recent Android; logic in a plain Kotlin module (`core/`) so it can be tested fast.
- JUnit for tests; acceptance tests named `S<n>_…` in `acceptance/src/test/kotlin/`.
- Data saved on the phone (Room, or DataStore for settings) — no accounts, no server.
- Folder rule: `core` never imports Android; `app` shows things, `core` decides things.
- Needs Android Studio; a Google Play developer account only for the Play Store.
