# Changelog

## 0.12.10 — 2027-01-02 — A tag the source never showed

- **A select read as a raw option id is named again.** The detailed read answers a tag with the id of its option and the options route of the source gives names without ids, so the vocabulary could never match: the id was minted as an option and the object wore a tag called `bafyrei…`. The import now asks the source for the option object and uses its name; an option the source cannot name is dropped and reported, never invented.
- **The inline-view notice says why.** The notice is written while the body is rendered, after the conversion has been tried — it was never a prediction. It now carries the reason, and an Anytype set built on a relation (`type` above all) is named as such instead of "composite".

## 0.12.9 — 2027-01-02 — Every mini-app collection wears its glyph

- **Projects, Areas and Bookmark folders are dressed too.** The import installs the mini apps itself and they arrive with no icon; dressing only the collections the import *filled* left the sidebar half arranged, since an import that recreates the source type `Projeto` files nothing in Projects. An icon already there is still never replaced.

## 0.12.8 — 2027-01-02 — One template per destination type, and an import that reaches its views

- **One template per destination type.** Contato, Empresa and Humano all land on the single `Profile` of the Contacts app, and the import minted a blank template for each of them: three templates named “Profile”, in three different collections, behind one creation button. The source type that IS the destination type speaks for the group — Humano on Profile, not Empresa — and the report names the types that share it.
- **An adopted type wears the glyph of that same source type**, so its icon no longer depends on the order the objects arrived in: `Profile` received a building in the last import.
- **The import no longer ends on a blank template.** A minted template has no result row, and the pass that mirrors template properties read it by key: the run died on `'any2any:blank-template:bookmark'` with 997 objects `partial` and no view converted. A template with no row is skipped, and the run reaches the views, the bodies and the files.
- **A fatal line says what broke**: `str(KeyError)` is the bare key, which is all the screen showed.

## 0.12.7 — 2027-01-02 — Relation restrictions by xKey, no junk columns, a retry on silence

- **A relation restriction names its targets by xKey**, the way the destination does (`['project','area']`, `['bookmark_folder']`). The import wrote the identifier of the twin collection — resolved to nothing by the client — and nothing at all once the columns moved onto the type: `Área`, `Projeto`, `Objetivo`, `Responsáveis` arrived unrestricted and `Tarefa` with an identifier. The mirrored type comes first, its collection is the fallback, and a source type with neither is named in the report.
- **The settings of the record are no longer columns**: `discussion_id` and `is_favorite` (plus `chat_id`, `has_chat`) describe the record, and the star of an object is read on its own route and written into the favourites of the account.
- **A view whose property has a namesake is built**: the key the view declares picks the binding, instead of the view being dropped as ambiguous.
- **A silent local engine is asked again** — three attempts for a read, for a write that provably never left, and for a write whose repetition is one outcome (the body of a page, the value of one column). Port probes keep their single attempt.

## 0.12.6 — 2027-01-02 — Icons on adopted types and app collections, a template where there was none

- **An adopted type without an icon gets the glyph of the source type it hosts.** Task, Bookmark and Profile arrive from the mini apps with none; an icon already there is never replaced, and nothing else of an adopted type is touched.
- **A collection the import fills is dressed the same way**: Projects, People, Organisations, Contact, Areas and Bookmark folders wear their own glyph, other collections the glyph of their type.
- **A blank template is minted for an adopted type that has no default template**, so the creation button offers the columns the import has just filled.
- **The files without an object say why**: the report counts the objects that did not finish, whose files have no owner to go back into yet, and says that resuming the import puts them back.

## 0.12.5 — 2027-01-02 — No property screen, English log, bookmark titles as links

- **The property matching screen is gone.** Its choices are decided by the import, with the default the dialog showed: a destination property is reused when it is the only candidate and nothing else competes for it, and created otherwise.
- **Every user-facing string is English**, in the log on screen, in the report reasons and in the exported report; the export is named `anytype-to-anytwo-import-report.json`.
- **A nameless object is `(Untitled)`**, not `(Sans titre)`, which was being written into the destination.
- **A bookmark whose URL lives only in its title** is imported with that link, so it shows as a card in the Bookmarks app instead of staying invisible.
- Verified against the destination: 161 of 162 imported bookmarks are listed in the Bookmarks app, templates and import-created collections carry their icons.

## 0.12.4 — 2027-01-01 — Bookmark URLs, icons on collections and templates

- **Bookmarks keep their URL.** The URL of a native bookmark was written naming the owner by xKey (`bookmark`) and the column by key (`url`), and the destination names both by identifier: every bookmark was refused with `dataset.not_declared` and arrived without a link. Owner and column are now read from the adopted bookmark type.
- **Collections are born with an icon.** The glyph of their type, or the library glyph for a collection mirroring one from Anytype; a source emoji still replaces it, since the destination stores both in the same field.
- **Templates wear the glyph of their type** when the source template carries no emoji.
- **Options of a type column follow their owner.** They travelled the collections route and came back `collection not found`, losing tags on the objects that brought new values.
- **Relations hold several values.** A column minted from an object with one value refused every later object with two; a single-valued column is widened when an object actually holds several.
- An icon refused by the destination never costs the collection or the template it was meant for.

## 0.12.3 — 2027-01-01 — Import start fix, Bookmarks app, apps shown automatically

- **The import no longer stops before it starts.** Keeping one template per type dropped the extra Anytype templates from the object list but left them among the documents read. The next pass looked one of them up and the whole import stopped on a bare `KeyError` with an object id, before any space, template or object was created. Dropped templates now leave both lists.
- **Templates before objects, for real.** With that fixed, each created type's template (the Anytype default reproduced, or a blank one named after the type) is created before the first object again.
- **Bookmarks follow the type list.** Bookmark objects skipped the type choice and became Page unless the hidden *native bookmarks* option was on. *Mini app · Bookmarks* now makes them Anytwo bookmarks with their URL, whatever that option says. A new type or Page chosen on the row is honoured too.
- **Contacts is a mini app, and Areas is offered.** The list shows *Mini app · Tasks*, *Mini app · Bookmarks* and *Mini app · Contacts*, then the *Areas*, *Projects*, *People* and *Organisations* collections.
- **No collection prompt for a type or a collection.** Importing only some types, a collection or some objects no longer asks for a destination collection. The type row decides where the objects go, and its *Also create the collection* box adds one. A source collection keeps its own name. Nothing else creates a collection per type behind your back.
- **Nothing to switch on by hand.** Before any template or object, the import sets up the Tasks, Bookmarks, Contacts and Collections mini apps, shows Tasks, Bookmarks and Contacts in the sidebar, and un-hides the Areas, Projects, People, Organisations and Contacts collections. This works in an existing space and in one the import creates. *Dual navigation* (Settings ▸ Experimental) is still yours to turn on.

## 0.12.2 — 2027-01-01 — Mini apps, one template per type, Page, conflict fix

- **No more stop on `type.xkey_conflict`.** The Tasks app owns the xKey `area`, so a source type named *Área* fell back to a hashed xKey that an earlier attempt had already created, and the whole import stopped. The importer now reuses the type that holds the xKey, and the xKeys of the mini app collections are reserved.
- **Mini apps set up before the import.** The import adds the Tasks, Bookmarks and Contacts mini apps to the destination when it lacks them, before the first type or object.
- **Mini apps in the type list, always.** Tasks, Bookmarks, Contacts and the Projects, People and Organisations collections are offered for every destination, including a space still to be created. A collection is resolved once its app exists.
- **One template per type.** Each type the import creates gets a single template, named after the type: the Anytype default template reproduced, or a blank one. No more “Template Anytype” or numbered variants. A type mapped onto an existing Anytwo type keeps its own template.
- **Anytype pages land on Anytwo's Page.** Anytype's built-in Page type (*Page*, *Página*…) no longer becomes a new type of the same name next to Anytwo's own. Its objects are born as Anytwo Page objects, the default type for new pages, with no extra type and no extra template. The type list preselects “Anytwo Page type” for it and drops the “Create the type” option; another name or an existing type can still be chosen on purpose.
- **Before you import.** The page and the import confirmation ask you to turn on *Dual navigation* (Settings ▸ Experimental) and to show the mini apps and collections in the space.

## 0.12.1 — 2027-01-01 — Contacts app in the type list

- **Contacts app in the type list.** The Contacts app's collections (Contacts, People, Organisations, or whatever the space calls them) are offered as destinations, labelled “Contacts app · <collection>”. Detection no longer depends on the Profile type being listed, and also recognises a collection whose default type is Profile.
- **The screen says why when Contacts is missing.** If the destination space has no Contacts app, or its collections cannot be read, a line under the type list says so instead of dropping the option in silence.
- **Note is no longer offered as a core type.** It appears only when the destination space actually has a Note type. Task, Bookmark and Profile remain.
- **No system rows.** Built-in system entries such as “Any” and “Page” no longer show up as destination types; “No type: import as a page” already covers pages.
- Leftover French labels in the destination menus are now English.

## 0.12.0 — 2027-01-01 — Anytype only, English only, type mapping

- **Anytype only.** Anytype is the only source, and the app no longer asks for one at startup. The Data Source, Import Mode and Additional Options sections are gone from the page; import is always Simple, with every fidelity option on except native bookmarks.
- **English interface.** Screens, file names and docs are English and the language selector is removed. Some log and report lines from the import engine are still in French and will be translated in the next release.
- **Type mapping.** Every Anytype type gets its own row: create it with its name or another name, use an existing Anytwo type (built-in types such as Task, Bookmark, Page and Profile, and the Contacts app collections), or import as pages. Types sharing a layout stay separate.
- **Collection per type**, optional, named after the destination type.
- **Templates before objects.** Anytype templates are reproduced; a type without one gets a blank template named after the destination type. Objects follow their type's template; extra properties land on the object only.
- **Cleaner properties.** No more unnamed id columns such as `66ed9370…` or `typeId`; properties stay on the object's own type instead of leaking to every type in a collection.
- **Files stay with their objects.** File blocks are read from every id field, and the source's backlinks are checked before a file is called orphaned.
- Fixes: the app no longer fails at startup when a removed script was still loaded; native blocks module restored; release workflow runs the existing UI tests.

## 0.11.2 — 2026-12-22 — Import reports, dynamic views and scoped cleanup

- Use dynamic collection membership for future saved collection views; preserve source filters.
- Rework the Anytype report with immediate errors, typed provenance, object/category search, grouped incompatibilities and separate reused counts. Collapse the technical log.
- Recreate native chats without source messages/title/icon, preserve collection icons, skip verified type metadata and disable synchronization mode.

## 0.11.1 — 2026-12-21 — Migration recovery, privacy and property matching

- Review property reuse once per existing destination collection, with global choices, safe explicit mappings and separate creation for unchecked matches.

- Preserve original Anytype property names for homonyms and track distinct source identities without adding automatic suffixes.

- Add an explicit Anytype authorization storage preference, private profile files from creation, and confirmed resume-data cleanup in reports/settings; retain Anytwo documents, reports and authorizations and block cleanup during imports.

- Stop Anytype imports on refused Anytwo connections without leaving uncertain intents for requests that were never sent; retain conservative treatment of timeouts.
- List unresolved creations in the displayed/JSON report, including pending space creations. Recover one verified empty page/view host after a lost reply; retry once immediately after a complete empty search. Keep ambiguous or unverifiable outcomes unresolved.
- Remove the 5,000-object simulation ceiling and improve queue bookkeeping.
- Bundle the official Anytype symbol locally, restrict browser resources with CSP and validate loopback Host headers while preserving Origin checks.

## 0.11.0 — 2026-12-18 — Persistent resume, import fidelity and translations

- Remove the fixed 500-object import ceiling and make source discovery cancellable.
- Persist source reads and destination identities to resume across restarts without blindly recreating objects, collections, properties, view hosts or files.
- Complete links and relations across selections; protect detected manual edits and block retries of uncertain creations.
- Add a server-side stop action and keep the import report available. Global-query incompatibilities remain unchanged.
- Complete French/English/German coverage for both source workflows, compatibility analysis, composed progress, nested errors and the import confirmation. Keep source names and identifiers untouched.

- Use Anytwo’s read-only creation stamp for Anytype system creation-date columns and view sorts; avoid duplicate collection properties while preserving custom homonyms.

- Convert Anytype inline `@` mentions to native object links in page text, tables, columns and the description. Mention targets join the import when linked items are enabled; otherwise the label stays as plain text with a report warning.
- Stop importing Anytype record bookkeeping (`Source object`, `template_name_prefill_type` and other internal keys) as Anytwo columns. Classification uses the verified property identity, never a label or a `template_` prefix, so custom properties such as `template_notes` are preserved; cleanup only removes columns this import created and tracked, and untranslatable template settings are reported.
- Fix property write failures: empty url/email/phone/number/date values are skipped instead of aborting the property, and relation columns always receive `any://` URI arrays.
- Stop creating a duplicate `X (Anytype)` text column when relation values point to objects that are not imported: the relation column is kept and only the missing references are dropped.
- Write page warnings and labels in the language chosen in the interface (French, English, German), and remove the bold markers that Anytwo displayed verbatim inside quotes.
- Preserve native toggles, columns, inline views, embedded properties, synced blocks, captions and media on the current Anytwo client. Server 0.5 HTML records remain valid editor markup; no version-based stripping is applied. Literal code and empty paragraphs are preserved.
- Translate the whole interface: every static label, plus report issues, API errors, progress and simulation messages, in English and German. The import window now fits the screen without zooming out.
- Publish French and English editions of every technical guide, with language switchers.
- Add a macOS double-click launcher (`Any2Any.command`) next to `start.bat` and the standalone Windows executable.
- Import native Anytwo templates with their content, properties and unambiguous collection defaults. Preserve an existing destination default when it differs.
- Convert top-level Anytype tables of contents to native dynamic blocks on compatible Anytwo versions. Keep nested tables of contents as static block links.
- Preserve compatible nested AND/OR filters, single-select comparisons and empty-value conditions in both stored queries and client controls.
- Link source collections directly to their Anytwo collection, and apply saved views to referenced collections, including archived source collections. Preserve compatible filters, sorts, groups and visible properties.
- Preserve date/time values without downgrading their destination descriptor. Display readable source type names, convert object mentions to inline links and correctly rewrite escaped internal link parameters.
- Place Anytype file/image property content at the start of the page instead of creating text columns. Keep attachment reuse across pages.
- Refresh the Anytype compatibility list, its translations and public documentation. Keep release-publication tests independent of locally built archives.

## 0.10.2 — 2026-11-16 — Migration fidelity

- Restore Anytype page and collection widgets in Anytwo Overview, in source order. Keep Link widgets as links, use Views for other layouts and skip built-in widgets such as Recently edited.
- Preserve compatible Anytype text filters and empty filter controls without dropping the saved view or its sort.
- Resolve linked Anytype file objects as attachments, including PDFs, and reuse file references across pages.
- Preserve underlining on compatible Anytwo versions. Import supported Anytype property blocks and create static links to headings for tables of contents.

## 0.10.1 — 2026-11-01 — Distribution layout

- Add a standalone Windows x64 ZIP with Any2Any.exe at the top level, a bundled _internal runtime and documentation in a subfolder.
- Group source/runtime files under app and development material under dev; adapt launchers, builders, tests and release automation.
- Preserve existing settings and both source import paths. Test the extracted executable before publication.

- Preserve gallery Fit image and use side peek unless full-page opening is explicitly requested.
- Clean source archive without credentials, private reports or development diagnostics.

- Conservation de Fit image et ouverture en side peek sauf indication explicite de pleine page.

## 0.9.3 — 2026-10-30 — Collections, inline views and chat archives

Experimental release focused on source fidelity and native Anytwo collections/views.

- Import inline queries and collections as native inline views, preserving supported filters and sorts. Include matching documents recursively when linked-object inclusion is enabled, with the same scope in the preview.
- Configure the actual default collection view: visible/hidden properties, column order and sorting by the original Anytype creation date.
- Store members’ properties directly in their collection supertags. Use type supertags as a fallback outside imported collections; avoid redundant Page memberships and artificial suffixed properties. Preserve nested collection navigation pages and parent memberships.
- Retrieve select options and colors through the Anytype v2 API, including unused options; translate the source `lime` color to Anytwo’s native `green`.
- Render images with native Markdown. Clean technical filename prefixes, preserve original names/extensions and reuse library files only after matching normalized name, size and SHA-256 content. Share transferred assets across pages within the same destination space.
- Preserve intentional empty paragraphs and pixel image widths. Approximate relative image widths against a 720 px block reference, with an explicit report warning.
- Add an optional, disabled-by-default chat archive import: one page per chat in the source space, grouped by day, with authors, timestamps, edits, replies, reactions and optional attachments. Chats remain excluded from ordinary object/type import; no messages are posted to Anytwo chats.
- Check chat-history pagination and completeness before destination writes. Include archives in the preview and JSON report.
- Hide linked-object inclusion for whole-space imports and exclude destination spaces explicitly marked deleted, removed or left.
- Reuse native view hosts and collection sources. Refuse unsupported filters, ambiguous properties and unconvertible active views instead of silently broadening results.
- Validation: **137 automated tests pass**, including regression and simulated HTTP integration coverage; targeted source/API and installed-client checks were also performed.

**Limits:** this remains an experimental preview. Simple imports create new copies; synchronization and automatic rollback are unavailable. Inline tables may be adapted to lists, collection column widths remain local client settings, and unsupported presentation settings are archived with warnings. These changes improve future imports; existing imports are not repaired automatically.

## 0.9.2 — 2026-10-29 — Import fidelity improvements

- Restore page emoji icons using Anytwo’s native icon property, and upload image icons as page metadata.
- Import collapsible text and heading blocks as native toggles, preserving nested content.
- Rebuild block columns using Anytwo’s native column format, retaining source widths and nested content without duplication.
- Preserve interactive checkboxes and their checked state inside tables.
- Import audio attachments as native file links recognized by Anytwo’s audio player.
- Resolve original attachment filenames and extensions from Anytype metadata, and use them for both uploads and document links.
- Import supported YouTube URLs as native embeds, replacing the previous HTML iframe approach.
- Preserve select options, including unused options, labels, colors and declared order. Improve property identifier resolution, descriptions, date/time settings and supported relation settings.
- Convert supported collection/page views into native saved views, remapping sources, filters, sorts, groups and property references. Unsupported or ambiguous filters reject the view instead of silently broadening its results.
- Archive source view layouts and property settings that have no safely supported equivalent, with explicit import warnings. Saved views are linked from the source position; interactive inline placement is not implemented.
- Remove visible underline/subscript/superscript HTML tags from ordinary text while preserving their content and reporting the formatting loss. Underline remains supported in HTML table cells; code stays literal. Text and background colors remain limited by Anytwo.
- Add regression and simulated HTTP integration coverage: 80 automated tests pass. Native rich-content formats were also checked against the installed client’s parser; the project owner verified the reported fixes in Anytwo.
