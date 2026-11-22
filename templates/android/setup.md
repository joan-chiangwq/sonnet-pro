### S1-T1 — set up the empty app
status: todo
files: settings.gradle.kts, build.gradle.kts, gradle.properties, gradle/*, gradlew, gradlew.bat, app/*, core/*, acceptance/build.gradle.kts, .gitignore
done when: Run in Android Studio shows a blank screen in the emulator; every check in .claude/kit.json passes; the :acceptance module depends on :core so the reviewer's tests can import it

<!-- Builder: three modules. :app (Compose UI, depends on :core), :core (plain
Kotlin/JVM, no Android imports, so its tests run fast), :acceptance (JVM tests
only, depends on :core; set `tasks.test { testLogging { events("passed", "failed") } }`
so passing tests print PASSED). Versions in gradle/libs.versions.toml.
Create the wrapper with `gradle wrapper`; write local.properties with
`sdk.dir=<Android SDK path>` and add it to .gitignore. If `gradle` or the Android
SDK is missing, stop and ask the owner to install Android Studio and run
`! brew install gradle`. -->
