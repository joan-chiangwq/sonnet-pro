### S1-T1 — set up the empty app
status: todo
files: App/*, App.xcodeproj/*, Core/*, Acceptance/Package.swift, .gitignore
done when: the app runs in the simulator showing a blank screen; `swift test --package-path Core` passes; Acceptance/Package.swift depends on Core so the reviewer's tests can import it

<!-- Builder: Core and Acceptance are Swift packages; the reviewer's tests live in
Acceptance/Tests/AcceptanceTests/ so they can't break the app or Core builds. -->
