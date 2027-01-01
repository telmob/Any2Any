# Anytype import fidelity

This document describes the current behaviour of the converter. The [Anytype usage guide](TECHNICAL-NOTES.md) covers selection and access. The [changelog](../CHANGELOG.md) keeps the history of changes.

## Properties and collections

Members of a source collection receive the target collection's supertag. Properties are written into that collection. A type supertag is a fallback for objects outside a collection when their properties need one. A source-global property can be carried by several target collections without becoming several source identities.

Columns declared without values are created. Choice options use the source vocabulary's labels and colours. `lime` is normalised to `green` and `gray` to `grey`. When a target column already exists, differences in settings or colours are reported. Missing options can be added.

Compatible settings, notably time presence and choice options, are transferred. Settings that cannot be applied are archived in `xFormat.any2any.sourceSettings` with a warning. Relation restrictions are applied only when their target types are resolved.

A date with time is stored in a datetime descriptor even when the source declares a plain date. This choice is made before values are written and preserves sorting. Source system dates needed by views are kept in columns separate from the destination's new creation dates.

File/image properties never become text columns. When retrieval is enabled, their content is added at the top of the page under the property label. Images use their inline rendering and other files an attachment link. This adaptation appears in the report.

Anytype's internal bookkeeping (`source_object`, `template_name_prefill_type` and the other system fields of the internal list) is never imported as a column. These keys are matched by identifier, never by label or prefix: a user property named `template_notes` whose key is a generated identifier is still imported. A template setting that cannot be translated is reported.

## Links and files

Collection links target the Anytwo collections directly. Collections are not duplicated as navigation pages. Mentions become inline links to the imported objects. Internal link rewriting removes the parameters and escapes of the original Anytype address.

Files linked as source objects are recognised, including PDFs. The name and extension are looked up in the metadata before transfer. The technical import prefix is removed when it is identifiable and followed by a readable name. Names made only of a hash are kept. The CSV MIME type is explicitly sent as `text/csv`.

The target file library is read once per import. Reusing an existing file checks the normalised name, the size and the SHA-256 of the bytes. Variants and thumbnails are excluded. One source file referenced by several pages reuses the same transfer in that space. The report details transfers and reuse.

Images use native Markdown and their pixel widths use the `any:image-width` marker. Relative widths are approximated against a 720 px reference, with the native 96 px minimum and a warning. The result is not proportional to every window width.

## Views

Selected collections and those referenced by views are resolved before pages are created. An archived source collection referenced by a view can receive its own compatible views. Collection configurations are stored in the native `dataviews` and `views` datasets, with the `default` table and its ordered views.

Nested AND/OR filters, simple comparisons, single-select comparisons, compatible empty conditions, `in`/`not_in`/`all_in` lists, presence and compatible text comparisons are remapped. Options and references are replaced by their target identifiers. Ascending/descending sorts, groups, visible properties and column order are kept when their configuration is transferable.

Unknown conditions, relative dates, contextual filters, custom sorts or incompatible empty rules cause an explicit refusal of the affected view. The active view is never silently replaced by a less filtered one. Definitions and errors remain in the JSON report.

Inline views use the `any:block` envelope of type `inline-view`. Their main configuration is stored under `<instance>.list`, with the source, filters and sort in `query.anyUi`. They reuse their source collection or the collection representing their source type. A source made of several collections is refused.

Compatible Anytwo versions accept inline table and kanban layouts. Older clients can use a replacement list. Groups and secondary views keep their client-specific limits. A pre-existing target collection containing out-of-scope objects is never used to silently widen the results of an imported view.

Width, manual order and presentation settings that are not applied are archived in `layoutSettings.any2any.sourceView`. The collection's views, properties and values stay distinct from the list of columns visible in a particular display.

## Templates and tables of contents

Templates of the concerned types and those explicitly referenced by collection views are read from the source API. They become native Anytwo templates with their content, icon, properties and collections. An empty collection can also receive its template.

The active view's default takes priority over the type default. Anytwo keeps one default per collection. Conflicting defaults or defaults that differ between views are reported. A default already present in an existing target collection is kept when it differs.

On compatible versions, top-level tables of contents become native dynamic `table-of-contents` blocks. Tables of contents placed inside another block move after their enclosing block, at page level: the Anytwo extension declares `top-level` placement. They stay native and dynamic with all heading levels. The report only flags the relocation.

## Blocks, formatting and media

Toggles and collapsible headings use the native `any:collapsible` markers. Columns use `any:columns` and `any:column`, with their nested content. A malformed layout keeps its content in sequence with a warning. Tables keep their cells and checkboxes. Empty paragraphs use a zero-width character so Markdown does not merge them.

YouTube videos use a native `embed` envelope. Audio files use the file links recognised by the client player. Icons use the universal `any.icon` property, with an emoji or a file reference. Enriched bookmarks become titled links.

The current Anytwo client interprets these native markers even when the server stores them as `html` blocks. They are sent without global stripping: removing them would lose column structure, inline views, embedded properties, captions and block synchronization. Unsupported source elements still receive individual, reported adaptations.

Underlining depends on the Markdown support of the Anytwo version. Text, background, block, cell and callout colours, alignment and advanced layouts with views inside callouts or columns remain limitations. Code tags are kept literally, including inside code blocks.

## Widgets and chats

Widgets based on an imported page or collection are added to the shared Overview in source order. Link stays Link and the other modes become Views. System sections and entries, including Recently edited, are ignored. Target duplicates between shared and personal widgets are avoided.

Chats and discussions are excluded from ordinary imports. The archive option reads the chats exposed by the space API and produces one page per chat, with authors, dates, replies, edits, reactions and files according to the options. Messages become archive content. Reading uses cursor pagination and an incomplete history stops before destination writes.

## References and validation

The test suite uses simulated sources and destinations. API re-reads, conversion replays and targeted checks of the client parser complete this validation. Rendering must be verified for the formats and versions in use.

- [Anytype v2 API](https://developers.anytype.io/docs/reference/v2/)
- [AnyBlock v2 format](https://github.com/anyproto/any-block/blob/main/format/v2/SPEC.md)
- [Anytwo HTTP API](https://docs.any.org/reference/http-api.html)
- [Anytwo reading and filters](https://docs.any.org/database/reading-data.html)
- [Anytwo editor](https://docs.any.org/types/editor.html)

The system creation date uses Anytwo’s native `createdAt` field. No duplicate “Creation date” column is created and no system timestamp is overwritten. Views and sorts use the Anytwo creation time, set during import; this difference is reported. A custom property with the same display name is still imported according to its identity.

## Matching properties in an existing destination collection

One dialog per collection lists Anytype and Anytwo properties (name and type) with a Reuse checkbox. Unique compatible matches are checked by default; ambiguous matches require an explicit choice. Unmatched properties appear at the end without a checkbox. Global actions reuse all unambiguous matches or create all separately. Confirmation resumes the import. One target property cannot receive two distinct source identities. Previously saved mappings are retained when resuming.

Unchecking a match creates a new property with `(Anytype)` and a number if needed when the name already exists. Without a collision, the source name is retained. A new collection retains all original names, including duplicates, without this dialog. Reused property settings remain unchanged; missing select choices may be added by existing processing. Matching reuses documents already read. The import waits before defining and filling properties; some pages may already have been created. Stopping uses the normal partial-report and resume mechanism.

## Report and resume updates after 0.11.1

Future collection imports use dynamic collection membership instead of fixed object ID lists. Compatible source filters remain intact.

The report shows errors first, counts previously imported objects, and provides searchable/category-filtered object and incompatibility views. Collections and files share the object list. Tooltips show category, source ID and typed provenance (space, collection, type, page, view or template). The technical log collapses when the import ends.

Cleanup can remove all resume mappings or data exclusive to the last completed Anytype import. A usage table retains mappings shared with other imports; older journals are protected as historical data. Cleanup preserves Anytwo documents, reports and authorization. A control also appears in configuration when the selected source and target spaces match saved resume data.

The chat option creates native chat objects without source titles, icons or messages and verifies their target type. Legacy archive plans remain supported but are no longer the action of this option. Collection emoji/image icons are restored. Technical object_type and target_object_type identities are excluded while preserving homonymous custom properties. Synchronization mode is disabled. Untranslatable relation restrictions list the types without target collections.

The audio_genre error occurred on another PC; the user deferred investigation unless it recurs. No live data repairs or writes were performed during this work.

## Fidelity fixes from a full space migration

A complete Anytype space of 985 objects was migrated and then repaired by hand in December 2026. Each repair became a behaviour of the converter.

A bookmark block renders a bookmark *object*. When that object is inside the import perimeter the body links the object, so the destination draws the card and the backlink appears on its own. The bare web address is kept only for an object left outside the perimeter, and the incompatibility is still reported.

A native template only displays the properties that already hold a saved value. Once the source values are mirrored, every remaining column of the collections owning the template receives its empty value, so an object created from that template is born with its fields visible. Nothing is invented. The `url`, `email`, `phone`, `number` and `date` formats are skipped because the server refuses an empty value for them instead of ignoring it.

A type without any template in the source leaves the creation button of its collection empty, and an object created by hand is born outside the directory and without its columns. An empty native template is minted for such a type, filed in the same collections as that type's objects and carrying the same columns. Files, collections and system types are excluded. `plan['blank_templates'] = False` turns this off.

A file whose bytes were never downloaded on this device makes Anytype hold the connection open. Downloads give up after fifteen seconds and raise `FileUnavailable`, which means missing file, not broken API: the object keeps its other content and the file is named in `report['files_unavailable']`. After ten such files the source is no longer serving file content, the run stops paying the timeout for the remaining files and says so once in the import messages.

A Markdown link to an object outside the import used to keep its `anytype://` address, dead in the destination. It now keeps its words and loses the link, exactly like an unmapped mention. A template instruction line ending with the `(@)` marker is removed, and a heading carrying a real label before that marker keeps the label. `plan['clean_template_hints'] = False` turns this off.

Every object is born as its type. The source type is recreated in the destination — name, a Lucide glyph chosen from the key, the name or the layout, and a default template — instead of a page filed into a collection. Properties stay carried by the collections, which keeps the inline views and the sets of the source working: an imported space can therefore show a type “Note” and a collection “Note”. `plan['mirror_types'] = False`, a destination without type routes or a destination that cannot be reached all bring back the former behaviour, and the report says why.

The archived objects and the bin of the source are imported into the Anytwo bin, visible and restorable in one click, instead of vanishing silently. An archived collection stays out: it is a place, and a place read from the bin would be reborn alive. `plan['import_archived'] = False` leaves them at the source; the inventory counts them either way.

The favourites of the source are starred in the destination. That list belongs to the account, not to the space: it is visible from every space. Only an object that really entered the import can be starred, and the count the source announced goes to the report either way. `plan['import_favorites'] = False` turns this off.

The files the source attaches to no object are imported and gathered on one page of the destination space. Until now a file arrived only because a block, a property, an icon or a cover named it: measured on 31 December 2026, a space of 985 objects holds 3305 file objects (2130 images, 929 files, 245 videos, 1 audio), and no list payload announces them. They surface through a search pass per file type, and a type the build does not declare is skipped instead of stopping the import. Only a whole-space import may call a file orphaned: under a collection, a type or an object selection, a file left behind was simply not selected. `plan['orphan_files'] = False` leaves them at the source; the announced count goes to the report either way.

A source bookmark becomes a native bookmark in the destination. Its address arrives in the `source` property and its favicon as an icon of format `file`, which the engine did not read: that was the reason for pages carrying a bare link and no icon. Both icon spellings are read now, the Bookmarks module is installed once when the destination space lacks it, and the URL is written as a value of the object, not as a line of text. A build or a space that refuses keeps the titled link of before, and refuses once, not once per bookmark. `plan['native_bookmarks'] = False` turns this off.

An object with the *Note* layout has no name in Anytype: its title is the first block of its body, and that is how the client shows it. Imported untouched, the object lands nameless — 141 objects called “(Sans titre)” in the January 2027 test import — with that very line repeated inside the body. The title is lifted back out: only a text block at the root of the body can become the name, only when the whole block fits, and an object the source really named is never touched. The line is moved, not copied, and the count goes to the screen and to the report (`lifted_titles`). This is not an option: it is a faithful reading of what the source displays.

The columns are carried by the type, no longer by a twin collection. That per-type collection was a leftover of the design where every object was born as a `page`: the source type had to survive as something, and a collection was it. Since every object is born with its type, it is a place, not a need — a type is a property owner in its own right, measured on the destination. The owner is therefore the type, falling back to a collection when the destination refuses columns on a type, when the mirror is off or when the type routes are missing. A collection is still created wherever a view requires one: an inline view reads a collection and nothing else, and the view code files its members itself. `plan['type_properties'] = False` restores the previous behaviour.

The seven optional behaviours are offered in the import screen, under ADDITIONAL OPTIONS: “Clear the template leftovers”, “Create a blank template for types without one”, “Recreate the source types in Anytwo”, “Import the archived objects and the bin”, “Carry the favourites over”, “Import the files without an object” and “Import the bookmarks as native bookmarks”, checked by default. The dry run announces what each will do. A screen that predates the options, or a plan written by hand, keeps the engine behaviour.

## What each source type becomes

Anytype gives different types the same layout: in the test vault the *action* layout carries both Goal and Task, and the user tells them apart without hesitating. Guessing for them is therefore impossible — neither the layout, nor the key, nor the name says whether their Tarefa is the Anytwo Task, a new type of the same name, or a new type under another name.

For every type in the selection, the import screen asks, under TYPE MAPPING:

- **Create the type “…”** — the type is created in Anytwo under the name of the source, with its Lucide glyph and its template. This is the default, and therefore what an older screen still produces.
- **Create a type under another name…** — the same, under the name typed in; the glyph follows the new name, and the template carries that name too.
- **Existing Anytwo type · …** — the type the destination space already has is adopted as it is. Its columns are not touched: a type belongs to the space and to all of its objects, not to the import, so the properties coming from the source go to the collection of the type. Nothing is lost, nothing is polluted.
- **No type: import as a page** — the objects of that type are born as `page`, exactly as before the type mirror.

The list of destination types is read from the chosen space (`GET /api/types`, itself `/v1/spaces/{id}/types`), without the hidden types and the system objects. The core types every Anytwo space carries — Task, Bookmark, Profile — are added to that list (Note is offered only when the space lists it, since a space has it only once something created it) and therefore offered even for a space still to be created, where there is nothing yet to read; their handle is their xKey, which the mirror resolves as well as an id. A type created under a name the space already carries is reused instead of duplicated, since the mirror looks by xKey then by name before creating, and a destination type that turns out not to exist is reported, with the source type recreated in its place.

Each row also carries a box, **create the collection too**. Ticked, a collection bearing the name of the type — the name it is born with here, renamed or adopted — is created beside the type, and the objects of that type become its members. The type keeps its own columns: the collection is a place, not a second set of properties. Unticked, nothing changes, and a type collection is still created as the fallback for objects whose properties have nowhere else to live.

The choice travels in the plan, one row per type, next to the collection destination: `type_mode` (`same`, `rename`, `existing`, `page`), `type_name`, `type_id` and `type_target_name`. The dry run repeats it type by type — “TYPE “Tarefa” → existing Anytwo type “Task” (74 object(s)); its columns stay unchanged.” — and refuses an empty name or a vanished destination type before anything is written. If the chosen type disappeared between the screen and the import, the report says so and the source type is recreated, rather than losing the type of 74 objects.

Every type created that way gets a template, and every template the import creates carries the name of the type as it is born in Anytwo: the creation button shows the template's name, so a template keeping the source name would lie about a renamed type, and an untitled one would say nothing at all. When a source type has several templates, the first takes the name of the type and the next ones add their own name after it, so the menu stays readable. When the source has a template for that type, it is reproduced, with its property values and its default status. Otherwise a blank template carrying the name of the type is created: Anytype lets a type live without a template, but the creation button of Anytwo then offers nothing, and a new object is born outside its collection and without its columns. A type adopted because it already existed keeps its own templates: one is added only where a collection requires it.

## Destination facts confirmed by that migration

Built-in types are static. `page` and `dataview` refuse a new property with `type.registered`. A source page carrying properties needs a type of its own in the destination.

A collection has no body: writing one returns `dataset.not_declared`. A portal page therefore cannot be a collection.

Membership propagates to ancestor collections, so sub-collections give per-area views without any filter.

An inline view reads a collection, never a type, and needs its `<!-- any:block -->` envelope in the body around the link to the collection. The view record alone draws nothing.

Blocks created by an import refuse per-block editing with `blocks.not_found`, even with the identifier the server itself returned. Only a whole-body text edit works on them.

The page that opens when a space is clicked cannot be written through the API.

There is no cancelled state for a task: a cancelled source status becomes done plus a note.

The bin of the destination is a collection with the literal id `bin`: filing an object into it is enough, and its `collections` then contains `bin`.

The favourites do not live in the space. `/v1/account` gives the `techSpaceId` of the account; the `favorites/v1` module lives there and its `entries` dataset takes one record per favourite, keyed by the `any://o/<space>/<object>` address of the object, with `parentId` and `pos` required.

The page tree of the destination is the `wiki` collection, present only when its module is installed, and its three properties (folder, parent, position) are written by id, not by key. The source has nothing equivalent to import: Anytype has no folder tree, its sidebar is made of widgets. Building that tree would be an opinion about organisation, not fidelity.

On the source side, two facts measured against a paired instance: archived objects and the bin are in no list payload and surface only through a filtered search, one pass per state; and the favourite is a checkbox property named `starred`, absent from the lists as well.

A custom type resolves by its id only: the space routes answer `type.not_found` to a mirrored xKey, and only the core types (`page`, `template`, `dataview`) have an xKey equal to their id. That was the cause of objects born as pages in spite of the types being created, and of the lost templates. The type route also refuses the `icon` field: the Lucide glyph travels in `iconCid`, as `icon:v2:` followed by the glyph assignment in the `io.anyproto.lucide` pack.
