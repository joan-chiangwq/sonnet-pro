## Defaults chosen for the owner (iphone)
- SwiftUI app (`App/`) on the latest iOS; logic in a Swift package (`Core/`) so it can be tested fast.
- Swift Testing for tests; acceptance tests named `S<n>_…` in `Core/Tests/AcceptanceTests/`.
- Data saved on the phone (SwiftData) — no accounts, no server.
- Folder rule: `Core` never imports SwiftUI; `App` shows things, `Core` decides things.
- Needs Xcode installed; a paid Apple developer account only when putting it on the App Store.
