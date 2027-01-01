# Any2Any — notes for coding agents

- Any2Any imports **Anytype** into **Anytwo**. Anytype is the only source and is read-only: never write to it.
- English only: code, comments, interface, messages, docs and file names.
- Run the suite with `python -B dev/run_tests.py` before every change; frontend checks are the `dev/tests/*.cjs` files run with `node`.
- The Anytwo write layer is `app/anytwo_backend.py`; `app/api_clients.py` keeps the HTTP clients. Do not duplicate writes elsewhere.
- Never start a real migration for a technical check. Use the demo mode (`python app/server.py --demo`) or a throwaway test space.
- Releases are published by GitHub Actions from `main` (`[publish-release]` in the commit message or a manual run). Notes live in `docs/releases/<version>.md`; the version is in `app/app_version.py`.
- Read `docs/DEVELOPMENT.md` and `docs/COMMON-FIXES.md` before working, and record useful decisions there.
