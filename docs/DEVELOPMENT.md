## Starting state

- Common base: main, commit `684c8867ac67b6f4752743d23c88040103b19a98`, release 0.9.3.
- Stable Anytype: `F:/Documents/ChatGPT/Any2Any`, main branch, unchanged files.
- Git worktree created separately. The Codex application refused to attach it as a managed worktree because the stable repository is outside the chat's declared roots. Explicitly use the prototype folder in commands; this is not a Git isolation failure.

## Launch

| Version | Launcher | Default port | Settings and reports |
|---|---|---|---|
| Stable Anytype | stable folder, start.bat | 8765 | APPDATA/anytype-anytwo-importer |
| Common application | start.bat | 8766 | APPDATA/any2any |
| Anytype engine check in development | dev/tools/development/anytype-dev.bat | 8877 | APPDATA/any2any-dev/anytype-dev |

## Preparing the common version

Build: python -B dev/tools/build_release.py. The dev/dist/Any2Any-<version>.zip archive contains only the application modules, static, READMEs/licence/changelog, user guides and the two main/demo launchers. BUILD.json carries the public file checksums and the ZIP has its separate SHA-256. An explicit allow-list excludes reports, secrets, Git metadata, tests and diagnostic tools. The build is reproducible and does not depend on the reports files.

Private reports/audits remain in reports, ignored by Git and excluded from the distribution. Do not delete user backups to clean the repository. __pycache__ caches for code and tests may be removed; other projects in the parent folder are not affected.

## Active folder and Windows build

GitHub Actions verifies Linux and Windows, builds the Windows x64 binary, then publishes both ZIPs and their SHA-256 in a new prerelease. Release 0.10.0 remains intact. Compiled files are under dev/build and are not versioned.
