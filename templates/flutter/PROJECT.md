## Defaults chosen for the owner (flutter)
- Flutter: one Dart codebase that runs on iPhone and Android.
- `flutter test` for tests; acceptance tests in `acceptance/S<n>/`.
- Data saved on the phone (shared_preferences or a local SQLite file) — no accounts, no server.
- Folder rule: `lib/core/` decides things and never imports Flutter; `lib/ui/` shows things.
- Needs the Flutter SDK, plus Xcode for iPhone and Android Studio for Android.
