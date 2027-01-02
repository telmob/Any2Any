"""Text the importer writes inside pages.

Page content is written by the Python engine before any display, so those
sentences live in their own catalog. Keys are stable identifiers.
"""

LANGUAGES = ('en',)

TEXTS = {
    'label.linked_page': 'Linked page',
    'notice.attachment_unavailable': 'Attachment not downloaded: {name}',
    'notice.table_skipped': 'Warning: table not imported',
    'notice.file_skipped': 'Warning: file not imported: {name}',
    'notice.content_unreadable': 'Warning: content could not be imported (unrecognized block structure).',
    'notice.link_not_rebuilt': 'Warning: link to “{name}” could not be rebuilt.',
    'notice.bookmark_no_url': 'Warning: bookmark without a usable URL.',
    'notice.toc_dynamic': 'Warning: dynamic table of contents not imported.',
    'notice.property_block': 'Warning: inline property not reproduced: {field}.',
    'notice.property_block_value': 'Source value: {value}',
    'notice.secondary_views': 'Warning: some secondary views were not converted.',
    'notice.views': 'Warning: some views were not converted; the source definition is kept in the report.',
    'notice.collection_view': 'Warning: inline collection or view not imported.',
    'notice.collection_view_reason': 'Warning: inline collection or view not imported: {reason}',
    'notice.table_complex': 'Warning: complex table not imported.',
    'notice.embed': 'Warning: embedded content not imported.',
    'notice.block_unsupported': 'Warning: unsupported block (“{type}”).',
    'notice.bookmark_not_imported': 'Warning: bookmark not imported: no URL found.',
    'notice.source_file': 'Warning: source file not imported.',
    'notice.dynamic_views': 'Warning: this object’s dynamic views or queries were not reproduced.',
    'notice.missing_links': 'Warning: some links point to Anytype objects that were not imported.',
    'notice.partial_properties': 'Warning: some properties or parts of this object were not imported.',
    'notice.rich_rejected': 'Warning: rich layout not reproduced.',
    'notice.content_failed': 'Warning: the original content could not be transferred. See the migration report.',
    'label.embed': 'Embedded content',
    'label.embed_processor': 'Embedded {processor} content',
    'label.youtube': 'YouTube video',
    'label.cover': 'Cover of {name}',
    'label.cover_short': 'Cover',
    'label.linked_object': 'Linked object',
    'label.view': 'View: {name}',
    'label.toc_links': 'Contents · {links}',
    'label.toc_empty': 'Contents: no reachable heading.',
    'label.toc_too_many': 'Contents: too many headings to group into one block.',
    'label.orphan_files': 'Files without an object',
    'label.orphan_files_intro': '{count} source file(s) belonged to no imported object: they are gathered here so that none of them stays behind in the source alone.',
    'chat.title': 'Chat archive **{name}** — {count} message(s).',
    'chat.intro': 'The authors and dates below come from Anytype. This page is an archive, not an active conversation.',
    'chat.unknown_date': 'Unknown date',
    'chat.unknown_author': 'Unknown author',
    'chat.edited': 'edited on {stamp}',
    'chat.reply': '↪ In reply to {target}',
    'chat.reply_missing': 'a message missing from this history ({id})',
    'chat.attachment': 'Attachment',
    'chat.attachment_unavailable': 'Attachment unavailable: {name}',
    'chat.attachment_missing': 'Attachment not imported: {name}',
    'chat.object_missing': 'Linked object not imported: {name} ({id})',
    'chat.reactions': 'Reactions: {list}',
    'chat.empty': 'This chat has no message.',
}


def language(value=None):
    """The importer writes English only; kept so older plans still load."""
    return 'en'


def activate(value=None):
    """Kept for callers of the former multilingual catalog: English only."""
    return None


def active():
    return 'en'


def page_text(key, lang=None, **fields):
    template = TEXTS[key]
    return template.format(**fields) if fields else template


def notice(key, lang=None, **fields):
    """A blockquote warning; quotes are written without inline markup."""
    return '> ' + page_text(key, lang, **fields)
