### S1-T1 — set up the empty app
status: todo
files: pubspec.yaml, pubspec.lock, analysis_options.yaml, .metadata, lib/*, test/*, android/*, ios/*, .gitignore
done when: `flutter run` shows a blank screen; every check in .claude/kit.json passes; `flutter analyze lib test` ignores acceptance/

<!-- Builder: `flutter create --empty --project-name app --platforms ios,android .`
then `git checkout -- README.md` if it changed it (the kit owns README.md).
Business rules go in lib/core/ (no Flutter imports) so the reviewer's tests in
acceptance/<stage>/ can test them without a device. -->
