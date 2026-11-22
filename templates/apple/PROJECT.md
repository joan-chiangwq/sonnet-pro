## Defaults chosen for the owner (apple)
- SwiftUI app (`App/`) on the latest iOS; logic in a Swift package (`Core/`) so it can be tested fast.
- The Xcode project is generated from a short recipe file (`project.yml`) by XcodeGen, never edited by hand.
- Swift Testing for tests; acceptance tests named `S<n>_…` in `Acceptance/Tests/AcceptanceTests/`.
- Data saved on the phone (SwiftData) — no accounts, no server.
- Folder rule: `Core` never imports SwiftUI; `App` shows things, `Core` decides things.
- Needs Xcode and XcodeGen (`brew install xcodegen`); a paid Apple developer account only for the App Store.
