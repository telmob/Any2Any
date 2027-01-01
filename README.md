# Any2Any — Anytype → Anytwo

**Any2Any** imports an **Anytype** space into **Anytwo**. It runs locally, reads Anytype through its local API, and writes into Anytwo through Anytwo's local API. Anytype is never modified.

> [!WARNING]
> **Experimental tool for Anytwo alpha builds.**
> There is no guarantee of compatibility with future Anytwo versions, or of the completeness of an import. APIs and data formats can change without notice.
> **Do not migrate the only copy of important data.** Back up first, import into a **new test space**, and check the result by hand. There is no automatic rollback.

## What it does

- **Select what to import**: a whole space, collections, types or single objects, with their linked objects.
- **Map every Anytype type**: each source type gets its own row, even when several types share the same layout (for example *Goal* and *Task*, both *Action*). For each one you choose to:
  - create a new Anytwo type with the same name,
  - create a new type with another name,
  - use an existing Anytwo type or a mini app: **Tasks**, **Bookmarks**, **Contacts**, and the **Projects**, **People** and **Organisations** collections (offered for a new space too, since the import sets those apps up),
  - or import its objects as plain pages.
- **Create a collection per type** (optional checkbox on each row): the collection takes the name of the destination type.
- **Mini apps set up first**: before anything else, the import adds the **Tasks**, **Bookmarks** and **Contacts** mini apps to the destination space when it lacks them.
- **One template per type, created first**: each type the import creates gets exactly one template, named after that type and created before any object. It reproduces the Anytype type's default template, or is blank when there is none. A type you map onto an existing Anytwo type keeps its own template. Imported objects are linked to their type's template, and properties the template lacks are added to the object only.
- **Content**: pages, properties, relations, formatted text, links, images and files. Files go back into the objects that own them; only files with no owner at all are gathered on one page.
- **Archived objects and the bin** go to the Anytwo bin; **favourites** are carried over.
- **Stop and resume**: mappings are kept between runs, so a resumed import completes links without duplicating objects.
- **Test before import**: **Test** shows the plan, type by type, without writing anything.
- **Report**: imported objects, adaptations, unsupported features and errors, with JSON export.

Import options are fixed to sensible defaults: every fidelity option is on, except importing bookmarks as native bookmarks, which is off.

## Before you import

1. In Anytwo, open **Settings ▸ Experimental** and turn on **Dual navigation**.
2. That is all. The import sets up and shows the **Tasks**, **Bookmarks** and **Contacts** mini apps and the **Areas**, **Projects**, **People**, **Organisations** and **Contacts** collections itself, in an existing space or in the one it creates, before any template or object. You do not need to create the space first.

## Getting started

**Requirements:** Anytwo and Anytype desktop apps running. The Windows standalone archive bundles Python; the source archive needs Python **3.10+** and no extra libraries.

1. Download the latest archive from [Releases](https://github.com/telmob/Any2Any/releases) and extract it into its own folder.
2. Open Anytwo and Anytype.
3. Start the app:
   - **Windows standalone**: `Any2Any.exe`
   - **Windows source**: `start.bat`
   - **macOS**: `Any2Any.command` (right-click ▸ Open the first time)
   - **Linux / terminal**: `./Any2Any.command` or `python3 app/server.py --profile unified`
4. Your browser opens `http://127.0.0.1:8766` (or the next free port, printed in the terminal).
5. Choose **Authorize in Anytype** and approve the pairing request.
6. Pick the content, the destination space and the type mapping. Run **Test**, then **Import**.
7. Close the terminal (or press `Ctrl+C`) to stop. Settings are kept.

`demo.bat`, `Any2Any.command --demo` or `python app/server.py --demo` starts a demo with sample content and no writes.

### Folder layout

The Windows archive has `Any2Any.exe` at the top, dependencies in `_internal/` and documentation in `documentation/`: keep them together. The source archive has the launchers at the top and the app under `app/`. The repository's `dev/` folder holds tests and tools and is not shipped.

### Privacy

The app listens on `127.0.0.1` only and needs no administrator rights. On Windows, settings live in `%APPDATA%/any2any` and a remembered Anytype key is protected with Windows DPAPI; on other systems remembering the key is opt-in and stored as plain text in the profile. Default API ports: `31310` for Anytwo, `31009` for Anytype.

## Known limitations

- Colours, text alignment, and views inside callouts or columns have no Anytwo equivalent.
- File and image properties, Graph and Calendar views are not imported.
- A global view maps onto one destination collection only.
- Bookmark previews and discussions are not recreated as such. Recreated chats have no messages, title or icon.
- Original creation and modification timestamps are not restored.
- Files are limited to 100 MiB.
- No continuous sync and no global rollback.

## Development

Run the suite with `python -B dev/run_tests.py` (or `dev\tools\development\test.bat` on Windows). See [technical notes](docs/TECHNICAL-NOTES.md) and [import fidelity](docs/IMPORT-FIDELITY.md).

## About

An independent project, **not affiliated with Anytype or Anytwo**. Distributed under the [GNU GPLv3](LICENSE). Maintained by [telmob](https://github.com/telmob); fork of the original Any2Any by Shampra. See the [changelog](CHANGELOG.md).
