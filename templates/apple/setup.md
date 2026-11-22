### S1-T1 — set up the empty app
status: todo
files: project.yml, App/*, Core/*, Acceptance/Package.swift, .gitignore
done when: `xcodegen generate` then Run in Xcode shows a blank screen in the simulator; every check in .claude/kit.json passes; Acceptance/Package.swift depends on Core so the reviewer's tests can import it

<!-- Builder: never write App.xcodeproj by hand. Write project.yml (XcodeGen's
short recipe: one iOS app target "App" from App/, depending on the local Core
package) and run `xcodegen generate` — it builds the Xcode project from it.
Add `App.xcodeproj/` to .gitignore: it is rebuilt by the first check every run.
Core and Acceptance are Swift packages; the reviewer's tests live in
Acceptance/Tests/AcceptanceTests/ so they can't break the app or Core builds.
If `xcodegen` is missing, stop and ask the owner to run `! brew install xcodegen`. -->
