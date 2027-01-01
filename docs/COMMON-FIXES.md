# Common fixes log

Backport base: main / 0.9.3 / 684c8867ac67b6f4752743d23c88040103b19a98.

|---|---|---|---|
| Published 0.9.3 state (Anytype properties, views, files and archives) | 684c886 | Yes, worktree base | 137 reference tests |

For every future fix, record the original commit, any adaptations and the tests performed. An uncommitted change or a message in another conversation does not mean it is integrated here. Avoid duplicating the same fix with diverging histories; prefer an independent common commit, then the main backport.

## Current preparation

- anytwo_backend.py boundary: compatible refactoring, isolated in a separate commit for a possible main backport. Not yet integrated into main.
- Preparation validation: 140 tests passed, JavaScript syntax checks and two simultaneous demonstration servers with an unchanged stable reference configuration. No real import performed.

- Common fix `192d0be`: server UTF-8 output on Windows, especially with redirection; candidate for an independent backport, not integrated into main.

- Inventory roots are not presented as an exact list of explicit permissions. Search limits and parents outside access remain reported.

- Next fix: reconstruction of block-type ancestors, distinct group for unresolved parents, asynchronous analysis with progress and cancellation. Block cache limited to one analysis, no modification of the Anytwo engine.

- Validation of this fix: 174 tests passed, including block-type parents, parents absent from search, asynchronous HTTP analysis, tracking during the network lock, cancellation and errors without leaking details. Browser journey checked with slowed fake responses.

- Validation: 185 tests passed. Concurrent reads verified, global cap tested, 529 delay and cancellation tested, reuse without re-reading successful blocks, cache invalidated by refresh. Fake network measurement (41 pages, 82 requests): 2.11 s serial, 1.33 s concurrent; this figure does not predict the real account throughput.

- Final verification: 185 Python tests, six frontend scenarios, balanced HTML tags and unique identifiers. The source fixtures were read back through the API; no Anytwo object was modified to test rollups.

- Validation of this optimization: 233 Python tests and eight frontend scenarios passed, including twelve regressions on unnecessary reads, exclusions/reinclusions, shared cache, reuse after delay and native icon. No real import triggered for these tests; performance on the user scope still to measure. Stable Anytype version clean and unchanged.

- Linked view validation: full suite of 245 Python tests and eight frontend scenarios passed, then 13 targeted view/icon tests and 25 engine tests after the last adjustments. Private replay of the five source pages: expected view counts confirmed, seven Base recettes views and quick filters present. Conversion by the client's real libraries in an isolated DOM: callouts without initial empty paragraph, Cave as an internal object link inside the callout, composed emoji recognized. No real import or write into Sri.

- Authorized common preparation: independent unified profile, source choice before access checks, one main launcher, local reuse of protected development secrets and reproducible public archive. Optional presentation settings openMode / galleryFitImage carried by the shared converter, without changing views that do not specify them. The profile and files of the stable Anytype version remain unchanged; no push or release.

- 0.10.1 organization: active folder F:/Documents/ChatGPT/Anytwo/Any2Any, modules and static moved under app, tests/tools/examples/private reports grouped under dev. Launchers and test imports adapted; user profiles unchanged. Clean source archive and standalone Windows x64 distribution (Any2Any.exe, _internal, documentation); EXE checked after extraction before publication, without a real import. Reorganization authorized for the local folder, GitHub and a new release, without rewriting 0.10.0.

- Common fix `03e08b2` for Anytype mentions: `<mention object_id="…">Name</mention>` becomes a native object link `any://o/…` in text, columns, tables, compound cells and the description. Link discovery recognizes mention targets; they join the scope when the linked-items option is enabled, otherwise the label stays plain text with a warning. No backfill of already imported pages. Validation: 278 Python tests passed, including paragraph, table, compound cell, out-of-scope target, empty label and simulation with or without link following.

- Common fix for Anytype bookkeeping properties (23 November 2026, revised): `source_object`, `template_name_prefill_type` and the other system identifiers (`unique_key`, `cover_*`, `set_of`, `default_template_id`…) no longer become Anytwo columns. Classification uses the verified property identity (`property_internal_keys`, then the identifier or key), never the label or a prefix: a custom property named `template_notes`, or labelled "Source object" with its own identity, is preserved, and a template setting that cannot be translated is listed in `template_settings_not_translated`. Safety net: every created column is recorded with its source identity, target collection and target column id; only those tracked columns whose identity is a verified system field are removed through `DELETE /collections/:id/properties/:propId` and listed in `removed_properties`. No deletion relies on a display name. Validation: 329 Python tests, including a custom identity under a system-like label, a system identity under a neutral label, end-to-end tracking and the report.

- Property values (23 November 2026): an empty value is no longer written for the url/email/phone/number/date formats, which removed the Anytwo `property.format_violation` error on the “source” property. A non-absolute address stays as text. Regression test added.

- Interface and error follow-up (23 November 2026): engine messages (issues, API errors, progress, analysis) are translated through a catalog of 144 templates, with names and identifiers reinserted. Relation columns always receive an array of `any://` URIs, removing the `property.format_violation` error on collections. The server must be restarted after a module update. Validation: 287 Python tests, a real read-only simulation fully in English, a simulated import without errors (0 of 237 objects).

- Relation normalization (23 November 2026): a relation value stored as a JSON list or a raw identifier is converted to `any://` URIs before writing; an unimported reference is skipped with a warning. Removes the `link "[...]" must be a plain any://<objectId> URI` error reported on the Regular collection. Validation: 288 Python tests and a simulated import of the real source with no property error.

- Partially imported relations: reuse the declared relation column instead of creating an “X (Anytype)” text duplicate; missing references are skipped with a warning.

- Current editor contract (25 November 2026): read-only API verification of server 0.5.0 and the installed 0.1.35 client formats. Storing comments as `html` blocks is normal: the client still interprets `any:collapsible`, `any:columns`, `any:callout`, `any:block` and image widths. Remove global `legacy_markup` fallback from both engines; views, embedded properties, synced blocks, captions and tables of contents retain their native content and settings. Unsupported elements still receive explicit individual adaptations. Tests cover both engines’ writes and synced-reference finalisation; an isolated DOM check using the exact client parser complements them without a real migration.

- Persistent Anytype resume: remove MAX_OBJECTS; private SQLite journal per source/account/destination; durable creation IDs, reusable interrupted reads, destination verification and cross-import reference completion. Explicit stop through /api/import/cancel; retain the stream until the report. Incompatible global queries remain reported limitations. No real migration or publication for local validation.

- Anytype creation recovery: persist original criteria and time before sending. After a lost reply, find the empty page or view host; adopt one unchanged match, or retry once immediately after a complete empty lookup. No temporary names or extra lookups after normal success. Failed/incomplete lookups and ambiguous/modified candidates never authorize recreation. Verify pagination totals, including beyond 200 results.

## Local privacy and explicit cleanup

The Anytype remembering preference applies to pairing and manual keys. Existing profiles keep their preference. Settings, reports and journal files are private from creation (directories 700 and files 600 on POSIX; inherited profile permissions on Windows). Protection failures stop the write.

Reports and settings offer deletion of the Anytype journal and SQLite companion files for all imports in the active profile. Nothing is deleted automatically; confirmation is required, with an incomplete-import warning. Reports, authorizations and Anytwo documents are retained. Resume mappings are lost, so a later import can create duplicates. Cleanup is refused during imports, including imports in another instance. The lock file is retained to keep a reliable shared lock.

- Homonymous properties: preserve exact source labels without automatic `(Anytype)` suffixes, even across different formats. Track each source identity to its target property independently, including without a journal; resume reuses these identities. Pre-existing target collections now use the matching dialog described below.

## Matching properties in an existing destination collection

One dialog per collection lists Anytype and Anytwo properties (name and type) with a Reuse checkbox. Unique compatible matches are checked by default; ambiguous matches require an explicit choice. Unmatched properties appear at the end without a checkbox. Global actions reuse all unambiguous matches or create all separately. Confirmation resumes the import. One target property cannot receive two distinct source identities. Previously saved mappings are retained when resuming.

Unchecking a match creates a new property with `(Anytype)` and a number if needed when the name already exists. Without a collision, the source name is retained. A new collection retains all original names, including duplicates, without this dialog. Reused property settings remain unchanged; missing select choices may be added by existing processing. Matching reuses documents already read. The import waits before defining and filling properties; some pages may already have been created. Stopping uses the normal partial-report and resume mechanism.

## Report and resume updates after 0.11.1

Future collection imports use dynamic collection membership instead of fixed object ID lists. Existing imports are not modified; compatible source filters remain intact.

The report shows errors first, counts previously imported objects, and provides searchable/category-filtered object and incompatibility views. Collections and files share the object list. Tooltips show category, source ID and typed provenance (space, collection, type, page, view or template). The technical log collapses when the import ends.

Cleanup can remove all resume mappings or data exclusive to the last completed Anytype import. A usage table retains mappings shared with other imports; older journals are protected as historical data. Cleanup preserves Anytwo documents, reports and authorization. A control also appears in configuration when the selected source and target spaces match saved resume data.

The chat option creates native chat objects without source titles, icons or messages and verifies their target type. Legacy archive plans remain supported but are no longer the action of this option. Collection emoji/image icons are restored. Technical object_type and target_object_type identities are excluded while preserving homonymous custom properties. Synchronization mode is disabled. Untranslatable relation restrictions list the types without target collections.

The audio_genre error occurred on another PC; the user deferred investigation unless it recurs. No live data repairs or writes were performed during this work.

- Report polish: compact view buttons, explicit chevrons, expanded details by default, immediate clickable tooltips that do not toggle the row, and orange/red details. Fixed heading and scrollable list; separate fixed resume card with concise text and centered actions. Restore hidden compact cleanup controls.
- Refresh: derive object IDs from type items because the public inventory summary has no objects array; refresh cleanup controls afterwards.
- Chat: use /catalog/general-chat/setup and verify the native layout on the system:general-chat/v1 bundle root. General chat is unique per space; never create an object with the nonexistent chat type.

## Anytype import fidelity after a full space migration (December 2026)

- Bookmark block: link the imported bookmark object instead of its web address, so the card and the backlink survive. Fallback to the external link only outside the import perimeter. `app/migration.py`, `dev/tests/test_import_fidelity.py`.
- Templates born bare: after `mirror_values`, write the empty value of every remaining column of the owning collections. Skip `url`, `email`, `phone`, `number` and `date`, refused empty by the server. `app/anytype_templates.py`.
- Type without a source template: mint an empty native template in the same collections as the type's objects. Files, collections and system types excluded. Off with `plan['blank_templates'] = False`.
- File that never reached the device: fifteen-second deadline, `FileUnavailable` raised, file named in `report['files_unavailable']`, and transfers abandoned after ten such files instead of paying the timeout for each. `app/api_clients.py`.
- Dead `anytype://` link in the body: keep the words, drop the link, like an unmapped mention. Template instruction lines ending with `(@)` removed, headings keep their label. Off with `plan['clean_template_hints'] = False`.
- Validation: the new cases live in `dev/tests/test_import_fidelity.py`; run `python -B dev/run_tests.py`. No live import was performed for this work.
