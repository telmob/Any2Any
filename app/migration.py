"""Opt-in Anytype v2 -> Anytwo v1 import. Never mutates the source.

Conservative by design: no silent drops, no destructive target operations, no
false 'success' if properties/content fail. Values need mapping by *id* after
creation; links are resolved only after all target objects have been created.
"""
from __future__ import annotations

from collections import Counter, deque
from datetime import datetime, timezone
import hashlib
from copy import deepcopy
from rich_content import (ImportedFile, inline_html, native_columns, native_toggle,
                          descendant_end, rebase, depth as block_depth, youtube_markdown,
                          file_html, file_anchor_html, checkbox_html, remove_unsupported_inline, image_markdown,
                          image_width)
from file_transfer import FileLibrary, strip_import_prefix
from view_conversion import (choice_options, enrich_descriptor, ViewConverter,
                             create_saved_views, modify_records, UnsupportedView)
from source_views import SourceViews, source_value, MISSING, is_recent_widget_document, is_recent_widget_block, RECENT_WIDGET_TARGETS
from inline_views import instance_id, inline_markdown, inline_records, property_names
from anytype_templates import Templates, is_template
from anytype_resume import ResumeSupport, fingerprint
from target_types import TypeMirror, decisions_from, glyph_for, icon_cid
import html
import json
import mimetypes
import re
import unicodedata
from urllib.parse import quote, unquote, urlparse, parse_qs

from api_clients import APIError, FileUnavailable, anytype_download, anytype_property_definitions, app_collection_ids, ensure_apps, show_apps
from anytwo_backend import (
                         create_space, create_collection, create_object, list_columns,
                         add_column, set_column_value, set_markdown, append_markdown,
                         attach_file, get_file_info, create_editor_block, add_membership,
                         delete_column, target_write, local_get, owner_path, _segment,
                         dress_collection)
from chat_archives import histories as chat_histories, markdown as chat_markdown
from page_text import page_text, notice, activate, language
from logic import identify_links, INTRINSIC_PROPERTIES, is_conversation, INLINE_MENTION_RE

SYSTEM = {x.replace('-', '_').replace(' ', '_').casefold() for x in INTRINSIC_PROPERTIES}
SYSTEM |= {'creation_date', 'last_modified_date', 'created_date', 'last_modified_by', 'created_by', 'last_opened_date', 'added_date', 'last_edited_by', 'last_edited_time'}
SYSTEM |= {'id', 'type', 'object_type', 'layout', 'icon', 'cover', 'description', 'name',
           'created_at', 'modified_at', 'created_by', 'modified_by', 'last_modified_by',
           'last_modified_date', 'creator', 'author', 'revision', 'space_id', 'workspace_id',
           'backlinks', 'links', 'internal_key', 'last_opened_date',
           'resolved_layout', 'origin', 'created_in_context', 'created_in_context_ref',
           'layout_align', 'is_archived', 'sync_status', 'import_type',
           'image_kind', 'participant_permissions', 'participant_status'}
SYSTEM |= {'source_object', 'sourceobject'}
TEXT = {'paragraph':'', 'heading_1':'# ', 'heading_2':'## ', 'heading_3':'### ',
        'quote':'> ', 'bulleted_list_item':'- ', 'numbered_list_item':'1. '}
KNOWN_UNSUPPORTED = {
    'dataview': 'Embedded collection / view',
    'table_of_contents': 'Table of contents',
    'property': 'Inline page property',
    'bookmark': 'Bookmark enrichi',
}
FILE_TYPES = {'image', 'file', 'video', 'audio', 'pdf'}
# A mini app collection the import fills: its own glyph, read in the client
# next to the collections this import creates. The app installs them without
# one, and "Projects" reads better as a board than as the folder its type
# wears.
APP_COLLECTION_GLYPHS = {'project': 'folder-kanban', 'person': 'users',
                         'contact': 'contact', 'organization': 'building',
                         'area': 'map', 'bookmark_folder': 'bookmark'}

# The destination bin is a collection with a literal id, filed like any other.
BIN_COLLECTION = 'bin'
BIN_NOTICE = {'archived': 'Archived at the source: filed into the Anytwo bin',
              'bin': 'In the bin at the source: filed into the Anytwo bin'}

# Once this many files have failed to arrive, the source is no longer serving
# file content: stop paying the timeout for every remaining file.
UNAVAILABLE_FILES_GIVE_UP = 10

# Anytype can return application/octet-stream (or a similarly generic MIME)
# even for a recognizable CSV. In that case Anytwo may treat it as an untyped
# document. The file name is just as important: the Anytwo server uses the
# extension to refine generic and text/plain content types.
GENERIC_MIMES = {
    '', 'application/octet-stream', 'binary/octet-stream',
    'application/x-octet-stream', 'application/x-binary',
    'application/unknown', 'application/download',
}


def normalized_mime(value):
    if isinstance(value, dict):
        value = value.get('mime_type') or value.get('mime') or value.get('media')
    return str(value or '').split(';', 1)[0].strip().casefold()


def safe_filename(value):
    """Keep the original extension and remove only path/control characters."""
    if not isinstance(value, str):
        return ''
    name = value.strip().replace('\\', '/').rsplit('/', 1)[-1].strip()
    name = ''.join(ch for ch in name if ch >= ' ' and ch != '\x7f')
    return name[:240] if name not in ('.', '..') else ''


def has_file_extension(filename):
    last = safe_filename(filename).rsplit('.', 1)
    return len(last) == 2 and bool(last[0]) and 1 <= len(last[1]) <= 12 and last[1].isalnum()


def file_metadata(doc):
    if not isinstance(doc,dict):return '', ''
    props=doc.get('properties') if isinstance(doc.get('properties'),dict) else {}
    aliases=doc.get('property_internal_keys') or {}
    normalized={}
    for data in (props,doc):
        for key,value in data.items():
            if isinstance(value,dict):value=value.get('text') or value.get('value')
            normalized[re.sub('[^a-z0-9]','',str(aliases.get(key) or key).casefold())]=value
    name=''
    for key in ('filename','originalfilename','originalname','name'):
        value=normalized.get(key)
        if isinstance(value,str) and value.strip():
            candidate=safe_filename(value)
            if not name or has_file_extension(candidate):name=candidate
            if has_file_extension(name):break
    mime=''
    for key in ('mimetype','filemimetype','mime','media'):
        candidate=normalized_mime(normalized.get(key))
        if candidate and candidate not in GENERIC_MIMES:mime=candidate;break
    ext=str(normalized.get('extension') or normalized.get('fileext') or normalized.get('fileextension') or '').strip().lstrip('.')
    if name and re.fullmatch('[a-zA-Z0-9]{1,12}',ext) and not name.casefold().endswith('.'+ext.casefold()):name+='.'+ext
    if normalized.get('origin') in ('clipboard','import','imported'):
        name=strip_import_prefix(name)
    return name,mime


def resolve_file_mime(filename, declared=None, downloaded=None):
    """Choose a MIME without changing other formats that already work.

    For .csv, always use text/csv: Windows/Anytype may call it text/plain,
    application/vnd.ms-excel or application/octet-stream. For other file
    types keep a specific MIME provided by Anytype; correct only a generic
    response via the original extension.
    """
    if filename.casefold().endswith('.csv'):
        return 'text/csv'
    declared = normalized_mime(declared)
    downloaded = normalized_mime(downloaded)
    if declared not in GENERIC_MIMES:
        return declared
    if downloaded not in GENERIC_MIMES:
        return downloaded
    guessed = normalized_mime(mimetypes.guess_type(filename)[0])
    return guessed if guessed not in GENERIC_MIMES else 'application/octet-stream'


def slug(value, suffix=''):
    text = unicodedata.normalize('NFKD', str(value)).encode('ascii', 'ignore').decode().lower()
    text = re.sub(r'[^a-z0-9]+', '_', text).strip('_')[:40] or 'import'
    return (text + ('_' + hashlib.sha1(str(suffix).encode()).hexdigest()[:7] if suffix else ''))[:63]


def display(doc, fallback):
    props = doc.get('properties') or {}
    name = props.get('name') if isinstance(props, dict) else None
    return str(name or doc.get('name') or fallback)


# Anytype stores its own record bookkeeping in the same property map as user
# values. These keys describe the record itself (import provenance, template
# prefill, cover geometry...) rather than user data, so importing them only
# creates junk columns. Matching is by identifier, never by user label.
INTERNAL_RECORD_PROPERTIES = frozenset({
    'import_type', 'source_object', 'template_name_prefill_type', 'object_type', 'target_object_type',
    'unique_key', 'default_template_id', 'default_type_id', 'default_view_type',
    'size_in_bytes', 'deletion_change_id', 'internal_flags',
    'featured_relations', 'recommended_relations', 'recommended_featured_relations',
    'recommended_hidden_relations', 'recommended_file_relations', 'recommended_layout',
    'header_relations_layout', 'set_of', 'order_id',
    'cover_id', 'cover_type', 'cover_x', 'cover_y', 'cover_scale',
    'icon_name', 'icon_option', 'plural_name', 'layout_width',
    # Record identifiers Anytype keeps in the same map as user values. They
    # name the record, never a column: imported, they become junk columns
    # like `typeId` beside the real ones.
    'type_id', 'object_type_id', 'template_id', 'relation_key', 'relation_format',
    'restrictions', 'snippet', 'mentions', 'identity', 'global_name',
    'space_dashboard_id', 'widgets', 'icon_image', 'icon_emoji',
    'file_ext', 'file_mime_type', 'last_used_date', 'source_filepath',
    'old_anytype_id',
    # Settings of the record, carried in the same map and measured in the
    # destination of the last import: `discussion_id` arrived as a choice
    # column on Página holding the identifier of the chat of the page, and
    # `is_favorite` as a checkbox beside it. The star of an object is read
    # from the source on its own route and written into the account list,
    # so the checkbox was junk next to the real columns.
    'discussion_id', 'is_favorite', 'chat_id', 'has_chat',
})
# Anytype template internals that carry record settings rather than user values.
TEMPLATE_SETTING_KEYS = frozenset({'default_template_id', 'default_type_id', 'default_view_type'})


def _normalized_key(value):
    """Compare identifiers in one spelling: `typeId`, `type-id`, `type id`.

    Anytype answers in camel case on some routes and in snake case on others.
    Without folding the two, `typeId` matched no system key and travelled as a
    user column.
    """
    text = str(value or '').replace('-', '_').replace(' ', '_')
    text = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', text)
    return text.casefold()


# An Anytype relation key is a generated id; a human label never is.
OPAQUE_KEY_RE = re.compile(r'(?:[0-9a-f]{24}|ba[a-z2-7]{30,})\Z')


def opaque_identifier(value):
    """True when this text is an Anytype id rather than something a user wrote.

    Nobody names a column `66ed937037b20b3498391d95`. That is the key Anytype
    generates for a relation, and the property vocabulary is what gives it a
    name. When the vocabulary has no entry — a relation the source no longer
    declares — the only column the import could create is one labelled with
    the raw id, which is junk, so the value is kept out of the destination and
    named in the report instead.
    """
    return bool(OPAQUE_KEY_RE.fullmatch(str(value or '').strip()))


def resolved_label(name, vocabulary=None, doc=None):
    """The label the import would give this property key."""
    aliases = (doc or {}).get('property_internal_keys') or {}
    vocab = vocabulary or {}
    meta = (vocab.get(str(aliases.get(name) or name).casefold())
            or vocab.get(str(name or '').casefold())
            or vocab.get(_normalized_key(property_identity(doc, name))) or {})
    return str(meta.get('name') or name or '')


def unnamed_identifier_property(name, vocabulary=None, doc=None):
    """True for a property the import could only label with a raw id."""
    return opaque_identifier(resolved_label(name, vocabulary, doc))


def identifier_properties(doc, vocabulary=None):
    """Keys dropped for having no name but an id — reported, never silent."""
    props = (doc or {}).get('properties')
    if not isinstance(props, dict):
        return []
    return sorted(str(key) for key, value in props.items()
                  if value is not None and not internal_property(key, vocabulary, doc)
                  and unnamed_identifier_property(key, vocabulary, doc))


def property_identity(doc, name):
    """Authoritative Anytype identity of a property key or label.

    `property_internal_keys` maps a human label to the real internal key. When
    it does, that key is the identity and the label must never be compared with
    the system-name list; a custom property may legitimately be called
    "Source object" while its identity is a generated id.
    """
    aliases = (doc or {}).get('property_internal_keys') or {}
    alias = aliases.get(name)
    return str(alias if alias is not None else (name or ''))


def internal_record_property(identifier):
    """True for Anytype record bookkeeping keys that are never user columns.

    Matching is by the explicit set of identifiers Anytype itself declares.
    User property keys are generated ids and may share a display label with a
    system field, so a `template_` prefix is never a signal of system origin.
    """
    key = _normalized_key(identifier)
    return bool(key) and key in INTERNAL_RECORD_PROPERTIES


def import_artifacts(doc, vocabulary=None):
    """Verified system identities present in a source document.

    Only identifiers Anytype itself declares are returned, resolved through
    `property_internal_keys`, so a same-named user property is never reported
    as an artifact.
    """
    props = doc.get('properties')
    if not isinstance(props, dict): return {}
    found = {}
    for key in props:
        identity = property_identity(doc, key)
        if not _is_system_identity(identity, key, vocabulary): continue
        meta = (vocabulary or {}).get(_normalized_key(identity)) or {}
        found[str(meta.get('name') or identity)] = identity
    return found


def _system_meta(meta):
    """True when a vocabulary entry declares a system/hidden/internal property."""
    if not isinstance(meta, dict):
        return False
    if any(meta.get(flag) is True for flag in ('hidden','is_hidden','isHidden',
                                               'system','is_system','isSystem',
                                               'internal','is_internal','isInternal')):
        return True
    return _normalized_key(meta.get('internal_key')) in SYSTEM


def _is_system_identity(identity, name, vocabulary=None):
    """True when this identity is a verified Anytype system property.

    A document may key properties by label. Without a `property_internal_keys`
    alias, the vocabulary disambiguates: an entry describing a custom property
    (different key/id, no system flag) keeps the label-keyed value.
    """
    key = _normalized_key(identity)
    if not (internal_record_property(identity) or key in SYSTEM):
        return False
    if str(identity) != str(name or ''):
        return True
    meta = (vocabulary or {}).get(str(name or '').casefold()) or {}
    identities = {_normalized_key(meta.get(field))
                  for field in ('key','id','internal_key') if meta.get(field)}
    return not (identities and key not in identities and not _system_meta(meta))


def internal_property(name, vocabulary=None, doc=None):
    """Exclude documented system keys and explicitly hidden Anytype metadata.

    Classification uses the resolved identity, never a display label whose
    alias points at a custom property. Never use a generic `unknown` format as
    a reason to discard user data.
    """
    identity = property_identity(doc, name)
    if _is_system_identity(identity, name, vocabulary):
        return True
    vocab = vocabulary or {}
    meta = vocab.get(str(name or '').casefold()) or vocab.get(_normalized_key(identity)) or {}
    return _system_meta(meta)


def creation_date_property(name, vocabulary=None):
    """Recognise the source stamp by identity, preserving custom homonyms."""
    spec = (vocabulary or {}).get(str(name).casefold()) or {}
    identity = str(spec.get('internal_key') or spec.get('key') or spec.get('id') or name)
    return (_normalized_key(identity) in {
        'created_date', 'createddate', 'createdate', 'creation_date',
        'creationdate', 'created_at', 'createdat', 'created_time'
    } and _is_system_identity(identity, name, vocabulary))


def custom_properties(doc, vocabulary=None):
    props = doc.get('properties')
    if not isinstance(props, dict): return {}
    return {str(key): value for key, value in props.items()
            if not internal_property(key, vocabulary, doc) and value is not None
            and not unnamed_identifier_property(key, vocabulary, doc)}


def is_bookmark(obj, doc=None):
    # API builds sometimes expose the layout instead of a built-in Type label.
    source=obj or {}; detail=doc or {}
    raw=source.get('raw') if isinstance(source.get('raw'),dict) else {}
    return any(str(value or '').casefold() in ('bookmark','bookmarks') for value in (
        source.get('type'),source.get('layout'),detail.get('type'),
        detail.get('layout'),raw.get('type'),raw.get('layout')))



def icon_file_id(icon):
    """File backing an object icon, in either spelling Anytype uses.

    A picture icon arrives as format 'image' and a favicon as format
    'file'. Both are an image file the destination can carry: reading one
    spelling only is what dropped every bookmark favicon.
    """
    if not isinstance(icon, dict) or icon.get('format') not in ('image', 'file'):
        return None
    return icon.get('file') or icon.get('object_id') or None


def url_in_text(text):
    """The URL an Anytype bookmark keeps in its title when it has no property.

    Some bookmarks reach the destination with their link only in the name,
    quotes included: such an object would land in the Bookmarks app without
    a card. The name is read as a URL when the whole of it is one.
    """
    value = str(text or '').strip().strip('"\u201c\u201d\u00ab\u00bb\'').strip()
    if value.startswith(('https://', 'http://')) and ' ' not in value:
        return value
    return None


def bookmark_url(doc):
    props = doc.get('properties') or {}
    for mapping in (props, doc):
        if not isinstance(mapping, dict): continue
        for key, value in mapping.items():
            if key.casefold() in ('url', 'source', 'source_url', 'link', 'web_url'):
                if isinstance(value,dict):
                    value=value.get('value') or value.get('url') or value.get('link')
                if isinstance(value, str) and value.strip().startswith(('https://','http://')):
                    return value.strip()
    return None


def mapped_relation(value, mapping):
    """any://<objectId> references for imported objects, or None if one is missing."""
    values = value if isinstance(value, list) else [value]
    if not values or not all(isinstance(v, str) and v in mapping for v in values):
        return None
    return ['any://' + mapping[v] for v in values]

def relation_references(value, mapping):
    """any:// references from a stored value (URI, raw id, or a JSON list).

    Returns None when a reference was never imported, so callers can skip the
    write instead of sending a value the destination will reject.
    """
    items=value
    if isinstance(value,str):
        text=value.strip()
        if text.startswith('['):
            try:items=json.loads(text)
            except ValueError:items=[value]
        else:items=[value]
    if not isinstance(items,(list,tuple)) or not items:return None
    refs=[]
    for item in items:
        if not isinstance(item,str):return None
        if item.startswith('any://'):refs.append(item)
        elif item in mapping:refs.append('any://'+mapping[item])
        else:return None
    return refs
def titled_link(title, url):
    label=str(title or url).replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')
    return f'[{label}]({url})'


def select_scope(inv, plan):
    selection = plan.get('selection') or {}
    kind = selection.get('kind')
    reasons = {}
    roots = []
    selected_cols = []
    target = plan.get('target') or {}
    if kind == 'space':
        roots = inv['objects'][:]+inv['collections'][:]
        selected_cols = inv['collections'][:]
        for item in roots: reasons[item['id']] = [f'Selected through the space “{plan["source_space"]["name"]}”']
    elif kind == 'collection':
        cid = selection.get('collection_id')
        col = next((c for c in inv['collections'] if c['id'] == cid), None)
        if not col: raise APIError('Unknown source collection (reload the space).')
        selected_cols = [col]
        roots = inv['members'].get(cid, [])[:]
        for item in roots: reasons[item['id']] = [f'Selected through the collection “{col["name"]}”']
    elif kind == 'types':
        keys = set(selection.get('type_keys') or [])
        matched = [t for t in inv['types'] if t['key'] in keys]
        if not keys or len(matched) != len(keys): raise APIError('Source type not found.')
        for typ in matched:
            for item in typ['items']:
                roots.append(item)
                reasons.setdefault(item['id'], []).append(f'Selected through the type “{typ["name"]}”')
    elif kind == 'objects':
        ids = set(selection.get('ids') or [])
        roots = [item for item in inv['objects'] if item['id'] in ids]
        if not ids or len(roots) != len(ids): raise APIError('Source object not found.')
        for item in roots: reasons[item['id']] = ['Selected individually']
    else:
        raise APIError('Missing source selection.')
    if not plan.get('import_archived', True):
        roots = [item for item in roots if not item.get('state')]
    unique = {}
    for item in roots: unique[item['id']] = item
    if target.get('space_mode') not in ('existing', 'create') or not target.get('space_name'):
        raise APIError('Espace cible invalide.')
    if target.get('space_mode') == 'existing' and not target.get('space_id'):
        raise APIError('Missing target space ID.')
    return list(unique.values()), reasons, selected_cols


def discover_documents(source, sid, inv, selected, reasons, follow, view_sources=None, check=lambda:None, progress=lambda message:None, keep_hidden=True):
    view_sources=view_sources or SourceViews(source,sid,inv)
    indexed = {item['id']:item for item in inv['all'] if not is_conversation(item)}
    # Also reference collection entities by name; they are not imported as pages.
    all_ids = {item['id'] for item in inv['all']}
    queue = deque(selected)
    queued = {item['id'] for item in selected}
    docs = {}; entries = {}; problems = []
    ignored = set(RECENT_WIDGET_TARGETS)
    while queue:
        check()
        obj = queue.popleft()
        queued.discard(obj['id'])
        if is_conversation(obj):
            continue
        oid = obj['id']
        if oid in entries or oid in ignored: continue
        if obj.get('state') and not keep_hidden:
            # Archived with the option off: out of the selection and out of the
            # links followed from it, so nothing drags it back in.
            ignored.add(oid)
            continue
        entries[oid] = obj
        if len(entries) == 1 or len(entries) % 25 == 0:
            progress(f'Reading Anytype: {len(entries)} object(s), {len(queue)} queued…')
        try:
            doc = view_sources.document(oid)
            if not isinstance(doc, dict): raise APIError('Object response is not JSON.')
            if is_recent_widget_document(doc,obj):
                ignored.add(oid)
                entries.pop(oid)
                continue
            if is_conversation(doc):
                problems.append((oid, 'Chat / discussion skipped (not importable)'))
                continue
            docs[oid] = doc
        except (APIError, ValueError) as e:
            problems.append((oid, f'Cannot read the source: {e}'))
            continue
        structural=set()
        for block in doc.get('blocks') or []:
            if not isinstance(block,dict) or block.get('type')!='dataview':continue
            if block.get('object_id'):structural.add(block['object_id'])
            if is_recent_widget_block(block):
                continue
            try:
                # Resolve even without follow, so conversion later uses the same
                # source definition. Only follow expands the import perimeter.
                view_sources.resolve(doc,block)
                if follow:
                    for ref in view_sources.matching(doc,block):
                        if ref in view_sources.items:indexed.setdefault(ref,view_sources.items[ref])
                        if ref in indexed and ref not in entries and ref not in queued:
                            reasons.setdefault(ref,[]).append(f'Document of the inline view of “{obj["name"]}”')
                            queue.append(indexed[ref]); queued.add(ref)
            except (APIError,UnsupportedView,ValueError,TypeError,KeyError) as exc:
                problems.append((oid,'Inline view documents could not be resolved: '+str(exc)))
        links = identify_links(doc, all_ids, oid)-structural
        for ref in sorted(links):
            if ref in ignored or ref in entries or ref in queued: continue
            if ref not in indexed:
                problems.append((oid, f'Reference to a collection / object that cannot be migrated: {ref}'))
            elif is_conversation(indexed[ref]):
                problems.append((oid, 'Link to a chat / discussion not imported'))
            elif follow:
                reasons.setdefault(ref, []).append(f'Linked from “{obj["name"]}”')
                queue.append(indexed[ref]); queued.add(ref)
    return entries, docs, problems


def block_file_id(block):
    """The file object a file block points at, in every spelling Anytype uses.

    Some builds answer `object_id`, others `target_object_id`, others nest
    the file under `file`. Reading only the first spelling left the block
    without an id: the body said "file not imported" and the file itself
    turned up later on the page of files without an object.
    """
    nested = block.get('file') if isinstance(block.get('file'), dict) else {}
    for source in (block, nested):
        for field in ('object_id', 'objectId', 'target_object_id', 'targetObjectId', 'hash'):
            value = source.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ''


# Source properties that name the object a file was added to.
FILE_OWNER_PROPERTIES = ('backlinks', 'created_in_context', 'createdInContext')


def reference_link(ref, mapping, target_sid, names):
    if ref not in mapping:
        return None
    return f'any://o/{target_sid}/{mapping[ref]}'


def replace_inline_links(text, mapping, sid, names, issues):
    # Anytype serialises inline @ mentions as HTML-like tags the client would
    # otherwise display verbatim. Both object_id and objectId are accepted.
    def mention(match):
        oid = unquote((match.group(1) or match.group(2) or '').strip())
        label = html.unescape(match.group(3)).strip() or str(names.get(oid) or oid)
        uri = reference_link(oid, mapping, sid, names)
        if not uri:
            issues.add('Mention of an object that was not imported')
            return label
        return titled_link(label, uri)
    text = INLINE_MENTION_RE.sub(mention, str(text))
    # AnyBlock inline links use Markdown with anytype://object?objectId=<id>.
    def old_url(m):
        label = m.group(1)
        params = parse_qs(m.group(2).replace(r'\&', '&'))
        oid = (params.get('objectId') or [''])[0]
        new = reference_link(oid, mapping, sid, names)
        if not new:
            # An anytype:// address is dead in the destination: keep the
            # words and drop the link, exactly like an unmapped mention.
            issues.add('Link to an object that was not imported')
            return label or str(names.get(oid) or '')
        return '[' + label + '](' + new + ')'
    text = re.sub(r'\[([^\]]*)\]\(anytype://object\?([^\s)]+)\)', old_url, text)
    return text


def _nested_fragment(blocks, mapping=None, sid=None, names=None, issues=None,
                     files_allowed=False, file_import=None):
    pieces=[]
    issues=issues if issues is not None else set()
    mapping=mapping or {}; names=names or {}
    i=0
    while i<len(blocks):
        block=blocks[i]; i+=1
        if not isinstance(block,dict):continue
        kind=block.get('type')
        if kind=='row':
            markup,consumed=rich_columns(blocks,i-1,mapping,sid,names,issues,files_allowed,file_import)
            if markup:
                pieces.append(markup);i+=consumed-1
                continue
        original=replace_inline_links(block.get('text') or '',mapping,sid,names,issues)
        text=inline_html(original)
        if kind in ('heading_1','heading_2','heading_3'):
            level=int(kind[-1]); pieces.append(f'<h{level}>{text}</h{level}>')
        elif kind=='table':
            markup=rich_table(block,issues,mapping,sid,names,files_allowed,file_import)
            pieces.append(markup or '<p>'+page_text('notice.table_skipped')+'</p>')
        elif kind=='code':
            pieces.append('<pre><code>'+html.escape(str(block.get('text') or ''))+'</code></pre>')
        elif kind in FILE_TYPES:
            fid=block_file_id(block)
            name=str(block.get('name') or kind)
            if files_allowed and file_import and fid:
                try:
                    imported=file_import(fid,name,block.get('mime_type'))
                    name=getattr(imported,'name',name)
                    uri=html.escape(str(imported),quote=True)
                    label=html.escape(name)
                    width=block_width(block)
                    size=f' style="width:{width}%;max-width:100%"' if width and width<=100 else f' style="width:{width}px;max-width:100%"' if width else ' style="max-width:100%"'
                    pieces.append(f'<img src="{uri}" alt="{label}"{size}>' if kind=='image' else file_anchor_html(imported,name))
                except APIError as exc:
                    issues.add('Nested file not imported: '+str(exc))
                    pieces.append('<p>'+page_text('notice.file_skipped',name=html.escape(name))+'</p>')
            else:
                issues.add('Nested file not imported (unavailable or option disabled)')
                pieces.append('<p>'+page_text('notice.file_skipped',name=html.escape(name))+'</p>')
        elif kind in ('row','column','group','table_row','table_cell'):
            nested=block.get('blocks') or block.get('children') or []
            if isinstance(nested,list):pieces.append(_nested_fragment(nested,mapping,sid,names,issues,files_allowed,file_import))
        elif kind=='divider':pieces.append('<hr>')
        elif kind in ('checkbox','check_list_item'):pieces.append(checkbox_html(text,block.get('checked',False)))
        elif kind in ('paragraph','text','quote','bulleted_list_item','numbered_list_item'):
            tag='blockquote' if kind=='quote' else 'p'
            marker='• ' if kind=='bulleted_list_item' else '1. ' if kind=='numbered_list_item' else ''
            pieces.append(f'<{tag}>{marker}{text}</{tag}>')
        else:
            # Unknown blocks retain their JSON via the normal converter, instead
            # of vanishing when their text field happens to be empty.
            md=render_blocks({'blocks':[block]},mapping,sid,names,files_allowed,file_import,issues,rich_mode=False)
            pieces.append('<div>'+inline_html(md)+'</div>')
        if block.get('background_color') or block.get('backgroundColor'):
            issues.add("Block background color")
    return ''.join(pieces)


def block_width(block):
    raw=(block.get('fields') or {}) if isinstance(block.get('fields'),dict) else {}
    style=(block.get('style') or {}) if isinstance(block.get('style'),dict) else {}
    width=block.get('width',raw.get('width',style.get('width')))
    try:
        val=float(width)
        if 0<val<=1: return max(5,min(100,int(val*100)))
        if 1<val<=2400: return int(val)
    except (ValueError,TypeError,OverflowError): pass
    return None


def rich_columns(blocks, row_index, mapping=None, sid=None, names=None, issues=None, files_allowed=False, file_import=None):
    """Read a v2 row + indented columns, returning HTML and consumed length.
    Indentation is authoritative in AnyBlock's flat block sequence.
    """
    row=blocks[row_index]
    try: base=int(row.get('indent',0))
    except (ValueError,TypeError): base=0
    last=row_index+1
    while last<len(blocks):
        try: level=int(blocks[last].get('indent',0))
        except (ValueError,TypeError,AttributeError): break
        if level<=base: break
        last+=1
    children=blocks[row_index+1:last]
    if not children: return '',1
    columns=[]
    for i,b in enumerate(children):
        if not isinstance(b,dict) or b.get('type')!='column' or int(b.get('indent',base+1))!=base+1:continue
        try: depth=int(b.get('indent',base+1))
        except (ValueError,TypeError): depth=base+1
        end=i+1
        while end<len(children):
            try: other=int(children[end].get('indent',0))
            except (ValueError,TypeError,AttributeError):break
            if other<=depth:break
            end+=1
        columns.append((b,children[i+1:end]))
    if not columns: return '',last-row_index
    count=len(columns)
    parts=[]
    for b,child in columns:
        width=block_width(b)
        if width is not None and width<=100: css=f'width:{width}%;'
        else: css=f'width:{round(100/count)}%;'
        parts.append('<td style="vertical-align:top;'+css+'">'+(_nested_fragment(child,mapping,sid,names,issues,files_allowed,file_import) or '&nbsp;')+'</td>')
    return '<table role="presentation" class="anytype-columns"><tbody><tr>'+''.join(parts)+'</tr></tbody></table>',last-row_index


def _table_cell_html(cell, issues, mapping=None, sid=None, names=None, files_allowed=False, file_import=None):
    """Keep AnyBlock v2 cell content, including compound blocks and checkboxes."""
    if cell is None:
        return ''
    if isinstance(cell, list):
        return _nested_fragment(cell,mapping,sid,names,issues,files_allowed,file_import)
    if isinstance(cell, dict):
        if cell.get('background_color') or cell.get('backgroundColor'):
            issues.add('Table cell colour not reproduced')
        kind = str(cell.get('type') or '')
        if kind in ('checkbox', 'check_list_item'):
            value=cell.get('text') or ''
            if mapping is not None and isinstance(value,str):
                value=replace_inline_links(value,mapping,sid,names or {},issues)
            return checkbox_html(inline_html(value),cell.get('checked',False))
        if isinstance(cell.get('blocks'), list):
            return _nested_fragment(cell['blocks'],mapping,sid,names,issues,files_allowed,file_import)
        value=cell.get('text') if cell.get('text') is not None else cell.get('value', '')
        if isinstance(value, (str,int,float,bool)):
            if mapping is not None and isinstance(value,str):value=replace_inline_links(value,mapping,sid,names or {},issues)
            return inline_html(value)
        return inline_html(json.dumps(value,ensure_ascii=False))
    if mapping is not None and isinstance(cell,str):cell=replace_inline_links(cell,mapping,sid,names or {},issues)
    return inline_html(cell)


def rich_table(block, issues, mapping=None, sid=None, names=None, files_allowed=False, file_import=None):
    """Encode the table for Anytwo, reporting specific cell conversion losses."""
    rows=block.get('rows') or []
    if not isinstance(rows,list) or not rows:return None
    columns=block.get('columns') or []
    col_html=''
    if isinstance(columns,list) and columns:
        colgroups=[]
        for col in columns:
            width=block_width(col) if isinstance(col,dict) else None
            colgroups.append('<col'+(f' style="width:{width}px"' if width and width>100 else
                                     f' style="width:{width}%"' if width else '')+'>')
        col_html='<colgroup>'+''.join(colgroups)+'</colgroup>'
    output=[]
    for ri,row in enumerate(rows):
        cells=row.get('cells',[]) if isinstance(row,dict) else row
        if not isinstance(cells,list):return None
        output.append('<tr>')
        for cell in cells:
            data=cell if isinstance(cell,dict) else {}
            tag='th' if (isinstance(row,dict) and (row.get('is_header') or row.get('isHeader'))) or (ri==0 and block.get('header')) else 'td'
            attrs=[]
            for k in ('rowspan','colspan'):
                try:
                    n=int(data.get(k,1))
                    if 1<n<100:attrs.append(f'{k}="{n}"')
                except (ValueError,TypeError):pass
            output.append(f'<{tag}'+(' '+ ' '.join(attrs) if attrs else '')+'>'+_table_cell_html(cell,issues,mapping,sid,names,files_allowed,file_import)+f'</{tag}>')
        output.append('</tr>')
    return '<table>'+col_html+'<tbody>'+''.join(output)+'</tbody></table>'


def youtube_embed(raw):
    return youtube_markdown(raw)


def bookmark_block_url(block):
    for container in (block, block.get('fields'), block.get('bookmark'), block.get('data')):
        if not isinstance(container,dict):continue
        for key in ('url','source','source_url','link','web_url'):
            value=container.get(key)
            if isinstance(value,dict):value=value.get('url') or value.get('value')
            if isinstance(value,str) and value.strip().startswith(('https://','http://')):
                return value.strip()
    return None


def bookmark_block_ref(block):
    """Source object a bookmark block points at, if the block carries one."""
    for container in (block, block.get('bookmark'), block.get('fields'), block.get('data')):
        if not isinstance(container,dict):continue
        for field in ('object_id','objectId','target_object_id','targetObjectId'):
            ref=container.get(field)
            if isinstance(ref,str) and ref.strip():return ref.strip()
    return None


def bookmark_block_title(block, names, fallback):
    # Anytype's embedded bookmark block often lacks a title, but points at
    # an object whose name is returned by the space inventory.
    for field in ('title','name','caption','text'):
        value=block.get(field)
        if isinstance(value,str) and value.strip():return value.strip()
    for field in ('object_id','objectId','target_object_id','targetObjectId'):
        ref=block.get(field)
        if ref and names.get(str(ref)):return names[str(ref)]
    for nested in ('bookmark','fields','data'):
        value=block.get(nested)
        if isinstance(value,dict):
            for field in ('title','name','caption'):
                label=value.get(field)
                if isinstance(label,str) and label.strip():return label.strip()
    return fallback


# An Anytype template body carries instruction lines such as "Insert new
# content or reference an existing one (@)". Every object created from the
# template keeps a copy; 240 of them had to be deleted by hand after the
# December 2026 migration. The (@) marker ending a short line is the
# signature, whatever the language of the source interface.
TEMPLATE_HINT_MARK = re.compile(r'(?:[\s*_:·—–-]|\*\*)*\(@\)\s*$')
# A heading carries a real label before the marker; an instruction line is a
# paragraph and holds nothing else.
TEMPLATE_HINT_LABELS = {'heading_1', 'heading_2', 'heading_3',
                        'toggle_heading_1', 'toggle_heading_2', 'toggle_heading_3'}


def clean_template_hints(blocks, issues):
    """Remove the template instruction lines copied into every object."""
    cleaned = []
    for block in blocks:
        text = block.get('text') if isinstance(block, dict) else None
        if not isinstance(text, str) or len(text) > 200 or not text.rstrip().endswith('(@)'):
            cleaned.append(block)
            continue
        kept = TEMPLATE_HINT_MARK.sub('', text).strip()
        if kept.count('**') % 2:
            kept = kept.removesuffix('**').removeprefix('**').strip()
        if kept and str(block.get('type') or '') in TEMPLATE_HINT_LABELS:
            cleaned.append({**block, 'text': kept})
            issues.add('Anytype template instruction marker removed')
        else:
            issues.add('Anytype template instruction line removed')
    return cleaned


# An Anytype object with the Note layout carries no title of its own: the
# client shows the first block of the body as its name. Imported as is, the
# object lands nameless — 141 objects called "(Sans titre)" in the January
# 2027 test import — and the title stays duplicated in the body. The title is
# lifted back out, exactly where the source reads it.
TITLE_BLOCKS = {'paragraph', 'heading_1', 'heading_2', 'heading_3', 'quote',
                'bulleted_list_item', 'numbered_list_item'}
# Names the source itself hands over when the object has none, in the
# languages the list endpoint can answer in.
UNTITLED_NAMES = {'', '(sans titre)', 'sans titre', '(untitled)', 'untitled',
                  '(ohne titel)', 'ohne titel', '(sem titulo)', 'sem titulo'}
# A title longer than this is a paragraph, not a name: it stays in the body.
TITLE_MAX = 120
INLINE_MARKS = re.compile(r'\*\*|~~|`|__')


def untitled(name) -> bool:
    """True when the name is the placeholder a source without one returns."""
    text = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode()
    return text.strip().casefold() in UNTITLED_NAMES


def plain_title(text: str) -> str:
    """The text of a block as a name: no markup, no link syntax, one line."""
    text = re.sub(r'\[([^\]]*)\]\([^)\s]*\)', r'\1', str(text or ''))
    text = INLINE_MARKS.sub('', text).replace('\u200b', '')
    return re.sub(r'\s+', ' ', text).strip(' *_#>-').strip()


def lifted_title(doc):
    """(title, body without it) for a nameless object, else (None, body).

    Only a text block at the root of the body can become the name, and only
    when the whole block fits in one: half a paragraph as a title, with the
    other half left in the body, would cut text instead of moving it.
    """
    blocks = doc.get('blocks')
    if not isinstance(blocks, list):
        return None, blocks
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or str(block.get('type') or '') not in TITLE_BLOCKS:
            return None, blocks
        text = block.get('text')
        if not isinstance(text, str):
            return None, blocks
        if not plain_title(text):
            continue            # an empty paragraph is spacing, not the title
        try:
            if int(block.get('indent', 0) or 0) > 0:
                return None, blocks
        except (TypeError, ValueError):
            pass
        title = plain_title(text)
        if len(title) > TITLE_MAX:
            return None, blocks
        return title, blocks[:index] + blocks[index + 1:]
    return None, blocks


def promote_nested_tocs(blocks, issues):
    """Place native TOCs after the enclosing root block without flattening its content."""
    result=[];pending=[]
    for block in blocks:
        if not isinstance(block,dict):
            result.append(block);continue
        depth=block_depth(block)
        if depth == 0 and pending:
            result.extend(pending);pending=[]
        if depth > 0 and block.get('type') in ('table_of_contents','tableOfContents'):
            pending.append({**block,'indent':0})
            issues.add('Table of contents moved after its enclosing block to preserve the native dynamic Anytwo component')
        else:
            result.append(block)
    return result+pending


def render_blocks(doc, mapping, sid, names, files_allowed, file_import, issues, rich_mode=True, native_embeds=None, keep_underline=False):
    blocks = doc.get('blocks') or []
    if not isinstance(blocks, list):
        issues.add('Unknown block structure')
        return notice('notice.content_unreadable')
    lines = []
    i=0
    while i<len(blocks):
        block=blocks[i]
        i+=1
        if not isinstance(block, dict): continue
        typ = str(block.get('type') or '')
        try: depth = min(max(0, int(block.get('indent', 0))), 12)
        except (TypeError, ValueError): depth = 0
        pad = '  '*depth
        txt = replace_inline_links(block.get('text') or '', mapping, sid, names, issues)
        if typ in TEXT or typ == 'checkbox' or typ.startswith('toggle'):
            cleaned = remove_unsupported_inline(txt, keep_underline)
            if cleaned != txt:
                issues.add('Underline/superscript/subscript not supported by the Anytwo Markdown import: text kept without tags')
            txt = cleaned
        if block.get('background_color') or block.get('backgroundColor'):
            issues.add("Block background color")
        def render_children(children):
            return render_blocks({'blocks':children},mapping,sid,names,files_allowed,file_import,issues,rich_mode=rich_mode,native_embeds=native_embeds,keep_underline=keep_underline)
        if typ in ('toggle','toggle_heading_1','toggle_heading_2','toggle_heading_3') and rich_mode:
            end=descendant_end(blocks,i-1)
            lines.append(native_toggle(block,rebase(blocks[i:end],depth+1),render_children,txt))
            i=end
        elif typ=='row' and rich_mode:
            markup,consumed=native_columns(blocks,i-1,render_children)
            if markup:
                lines.append(markup);i+=consumed-1
            else:
                issues.add('Column layout not rebuilt: content kept in sequence')
        elif typ in TEXT:
            prefix = TEXT[typ]
            if typ == 'quote': prefix = '> '
            # A blank source paragraph is intentional spacing; Markdown
            # blank lines alone collapse. A zero-width character keeps a node.
            lines.append((pad + prefix + (txt if txt else '\u200b')).rstrip())
        elif typ == 'checkbox':
            lines.append(pad + ('- [x] ' if block.get('checked') else '- [ ] ') + txt)
        elif typ in ('code',):
            lang = re.sub('[^a-zA-Z0-9_+-]', '', str(block.get('language') or ''))
            lines.append(f'```{lang}\n{block.get("text") or ""}\n```')
        elif typ in ('callout','toggle','toggle_heading_1','toggle_heading_2','toggle_heading_3'):
            if typ != 'callout': issues.add('Toggle blocks (collapsing lost)')
            symbol = (block.get('icon') or {}).get('emoji', 'ℹ️') if isinstance(block.get('icon'), dict) else 'ℹ️'
            lines.append(f'{pad}> {symbol} {txt}' if typ=='callout' else pad+'**'+txt+'**')
        elif typ == 'divider': lines.append('---')
        elif typ == 'row':
            markup,consumed=rich_columns(blocks,i-1,mapping,sid,names,issues,files_allowed,file_import) if rich_mode else ('',1)
            if markup:
                lines.append(markup)
                i+=consumed-1
                issues.add('Columns preserved as HTML (rendering to check in Anytwo)')
            else:
                issues.add('Column layout simplified')
        elif typ in ('column','group'):
            # A column/group without its parent row cannot be reconstructed.
            issues.add('Column layout simplified')
        elif typ in ('video','bookmark') and rich_mode and youtube_markdown(block.get('url') or ''):
            lines.append(youtube_markdown(block['url'],str(block.get('id') or i),page_text('label.youtube')))
        elif typ in FILE_TYPES:
            fid = block_file_id(block)
            name = str(block.get('name') or (typ+' '+fid[:10]))
            if fid and files_allowed:
                try:
                    uri = file_import(fid, name, block.get('mime_type'))
                    name=getattr(uri,'name',name)
                    if typ=='image' and block.get('style')!='link':
                        lines.append(image_markdown(uri,name,image_width(block,uri,issues)))
                    else:lines.append(file_html(uri,name))
                except (APIError, ValueError) as e:
                    issues.add(f'File unavailable: {name} ({e})')
                    lines.append(notice('notice.file_skipped',name=name)+'.')
            else:
                issues.add('Files not imported'+(' (option disabled)' if not files_allowed else ' (no identifier)'))
                lines.append(notice('notice.file_skipped',name=name)+'.')
        elif typ == 'link':
            oid = str(block.get('object_id') or '')
            name = names.get(oid, oid or page_text('label.linked_object'))
            uri = reference_link(oid, mapping, sid, names)
            if uri: lines.append(f'[{name}]({uri})')
            else:
                issues.add('Link to an object that was not imported')
                lines.append(notice('notice.link_not_rebuilt',name=name))
        elif typ == 'bookmark':
            # An Anytype bookmark block renders an *object*. Linking that object
            # keeps the card and the backlink; the bare web URL loses both.
            url = bookmark_block_url(block) or ''
            ref = bookmark_block_ref(block)
            title = bookmark_block_title(block,names,url)
            uri = reference_link(ref, mapping, sid, names) if ref else None
            if uri:
                lines.append(titled_link(names.get(str(ref)) or title or url or ref, uri))
            else:
                issues.add('Enriched bookmark not reproduced')
                lines.append(titled_link(title,url) if url else notice('notice.bookmark_no_url'))
        elif typ in ('table_of_contents','tableOfContents'):
            issues.add('Table of contents not reproduced')
            lines.append(notice('notice.toc_dynamic'))
        elif typ == 'property':
            issues.add('Property embedded in the page not reproduced')
            field = block.get('key') or block.get('property') or '(inconnue)'
            value = (doc.get('properties') or {}).get(field, '')
            lines.append(notice('notice.property_block',field=field) +
                         (' '+page_text('notice.property_block_value',value=json.dumps(value, ensure_ascii=False)) if value else ''))
        elif typ == 'any2any_property':
            lines.append(block['markdown'])
        elif typ == 'any2any_toc':
            lines.append(block.get('markdown') or block['marker'])
        elif typ == 'any2any_inline_view':
            lines.append(block['markdown'])
            if block.get('failed'):lines.append(notice('notice.secondary_views'))
        elif typ == 'any2any_saved_view':
            lines.append(titled_link(page_text('label.view',name=str(block.get('name') or 'Anytype')), 'any://o/'+sid+'/'+block['target_id']))
            if block.get('failed'):
                lines.append(notice('notice.views'))
        elif typ == 'dataview':
            reason=str(block.get('unsupported_reason') or '').strip()
            issues.add('Embedded collection / view not reproduced')
            lines.append(notice('notice.collection_view_reason',reason=reason) if reason
                         else notice('notice.collection_view'))
        elif typ == 'table':
            markup=rich_table(block,issues,mapping,sid,names,files_allowed,file_import) if rich_mode else None
            if markup:
                lines.append(markup)
            else:
                # Rebuild what we can in Markdown without discarding text.
                rows=block.get('rows') or []
                values=[]
                for row in rows:
                    cells=row.get('cells',[]) if isinstance(row,dict) else row
                    if not isinstance(cells,list):continue
                    def cell_markdown(cell):
                        if isinstance(cell,dict) and isinstance(cell.get('blocks'),list):
                            return render_blocks({'blocks':cell['blocks']},mapping,sid,names,files_allowed,file_import,issues,rich_mode=False)
                        if isinstance(cell,list):
                            return render_blocks({'blocks':cell},mapping,sid,names,files_allowed,file_import,issues,rich_mode=False)
                        value=cell.get('text',cell.get('value','')) if isinstance(cell,dict) else cell
                        return replace_inline_links(str(value) if value is not None else '',mapping,sid,names,issues)
                    values.append([cell_markdown(c) for c in cells])
                if values:
                    width=max(len(r) for r in values)
                    for ri,row in enumerate(values):
                        lines.append('| '+' | '.join(x.replace('|','\\|').replace('\n',' ') for x in (row+['']*(width-len(row))))+' |')
                        if ri==0:lines.append('| '+' | '.join(['---']*width)+' |')
                    issues.add('Table converted to Markdown (rich structure not guaranteed)')
                else:
                    issues.add('Complex table not reproduced')
                    lines.append(notice('notice.table_complex'))
        elif typ in ('embed','equation'):
            content = str(block.get('text') or block.get('url') or '')
            processor = str(block.get('processor') or 'latex')
            if processor in ('latex','mermaid','graphviz','chart','kroki','excalidraw','drawio'):
                lang = 'math' if processor=='latex' else processor
                lines.append('```'+lang+'\n'+content+'\n```')
                issues.add(f'Embedded “{processor}” rendering replaced by its source code')
            elif rich_mode and youtube_markdown(content):
                lines.append(youtube_markdown(content,str(block.get('id') or i),page_text('label.youtube')))
            elif content.startswith(('https://','http://')):
                lines.append(f'[{page_text("label.embed_processor",processor=processor)}]({content})')
                issues.add(f'External “{processor}” embed replaced by a link')
            else:
                issues.add(f'“{processor}” embed not reproduced')
                lines.append(notice('notice.embed'))
        elif typ in ('title','description','featured_properties','icon','chat','widget'):
            issues.add('System block or widget not reproduced')
        else:
            issues.add(f'Unknown block “{typ or "no type"}”')
            lines.append(notice('notice.block_unsupported',type=typ))
            # Preserve the raw data, rather than silently throwing it away.
            lines.append('```json\n'+json.dumps(block,ensure_ascii=False,indent=2)+'\n```')
    return '\n\n'.join(line for line in lines if line)


def hydrate_bookmark_blocks(doc, source, sid, names, cache=None):
    """Resolve source bookmark references when block metadata omits the title.

    Do not fetch remote websites. Only read local Anytype object metadata.
    """
    cache = cache if cache is not None else {}
    enriched = None
    for index,block in enumerate(doc.get('blocks') or []):
        if not isinstance(block,dict) or block.get('type') != 'bookmark':continue
        ref=block.get('object_id') or block.get('objectId') or block.get('target_object_id')
        if not ref:continue
        title=bookmark_block_title(block,names,None)
        url=bookmark_block_url(block)
        if title and url:continue
        if ref not in cache:
            try:cache[ref] = source.object_detail(sid,str(ref))
            except (APIError,ValueError,TypeError):cache[ref]={}
        detail=cache.get(ref)
        if not isinstance(detail,dict):continue
        candidate=display(detail,'')
        fallback_url=bookmark_url(detail)
        if candidate:names[str(ref)]=candidate
        updated=dict(block)
        if candidate and not title:updated['title']=candidate
        if fallback_url and not url:updated['url']=fallback_url
        if updated != block:
            if enriched is None:enriched=[dict(b) if isinstance(b,dict) else b for b in doc['blocks']]
            enriched[index]=updated
    if enriched is not None:return {**doc,'blocks':enriched}
    return doc


def write_markdown_with_embeds(target, sid, oid, markdown, native_embeds, issues, *, writer=None):
    """Resolve legacy markers to native envelopes; never emit iframe source."""
    for index,embed in enumerate(native_embeds):
        replacement=youtube_markdown(embed.get('url',''),str(index),page_text('label.youtube'))
        if replacement is None:
            replacement=titled_link(page_text('label.embed'),embed.get('url',''))
            issues.add('Unrecognized embed: external replacement link')
        markdown=markdown.replace(f'ANYTWO_NATIVE_EMBED_{index:04d}_PLACEHOLDER',replacement)
    return (writer or set_markdown)(target,sid,oid,markdown)


def source_format(name, value, metadata):
    record = metadata.get(name.casefold()) or {}
    fmt = str(record.get('format') or '').casefold()
    if fmt: return fmt
    if isinstance(value, bool): return 'checkbox'
    if isinstance(value, (int,float)): return 'number'
    if isinstance(value, (list,tuple)): return 'multi_select' if all(isinstance(x,str) for x in value) else 'unknown'
    return 'text' if isinstance(value,str) else 'unknown'


def column_shape(fmt, value, issues):
    """Returns descriptor, value; caller rewrites object refs separately."""
    if fmt in ('text','email','url','phone'):
        kind = 'string'; form = {'type':fmt if fmt!='text' else 'text'}
        return kind, form, str(value)
    if fmt == 'number' and isinstance(value, (int,float)) and not isinstance(value,bool):
        return 'number', {'type':'number'}, value
    if fmt == 'checkbox' and isinstance(value,bool):
        return 'boolean', {'type':'checkbox'}, value
    if fmt == 'date' and isinstance(value,str):
        return 'datetime', {'type':'date' if 'T00:00:00' in value or len(value)==10 else 'datetime'}, {'$date':value[:10]+'T00:00:00Z' if len(value)==10 else value}
    if fmt in ('select','multi_select'):
        vals = value if isinstance(value,list) else [value]
        if all(isinstance(x,str) for x in vals):
            options = {slug(x, x): {'name':x} for x in vals}
            return 'array', {'type':'choice','options':options,'config':{'multiple':fmt=='multi_select'}}, list(options)
    issues.add(f'Property “{fmt}” kept as text (format cannot be mapped)')
    return 'string', {'type':'longtext'}, json.dumps(value,ensure_ascii=False) if not isinstance(value,str) else value


def date_has_time(value):
    if isinstance(value, dict):
        value = value.get('$date')
    if not isinstance(value, str) or 'T' not in value:
        return False
    try:
        instant = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if instant.tzinfo:
            instant = instant.astimezone(timezone.utc)
        return bool(instant.hour or instant.minute or instant.second or instant.microsecond)
    except ValueError:
        return True



def declared_properties(type_document, vocabulary):
    """Read actual Anytype v2 type schema, including columns without values."""
    candidates = type_document.get('property_definitions')
    if candidates is None:
        candidates = (type_document.get('type_settings') or {}).get('property_definitions')
    if candidates is None: candidates = type_document.get('properties')
    if not isinstance(candidates, list): return []
    out, seen = [], set()
    for raw in candidates:
        if not isinstance(raw, dict): continue
        key = str(raw.get('property') or raw.get('key') or raw.get('name') or '').strip()
        if not key: continue
        identity = str(raw.get('internal_key') or key)
        meta = vocabulary.get(_normalized_key(identity)) or vocabulary.get(key.casefold()) or {}
        identity=str(raw.get('internal_key') or meta.get('internal_key') or meta.get('key') or meta.get('id') or key)
        label = str(raw.get('name') or meta.get('name') or key)
        if (internal_record_property(identity) or internal_property(identity, vocabulary)
                or key.casefold() in seen or opaque_identifier(label)):
            # A declared property the vocabulary cannot name would become a
            # column labelled with its raw id: skip it, never invent a name.
            continue
        fmt = str(raw.get('format') or meta.get('format') or 'text').casefold()
        options = raw.get('options') or meta.get('options') or []
        seen.add(key.casefold())
        out.append({**meta, **raw, 'key':key,'name':label,'format':fmt,'options':options})
    return out


def declared_column_shape(spec):
    """Provide a column definition without fabricating a dummy property value."""
    fmt = spec['format']
    if fmt in ('text','url','email','phone'):
        return 'string', {'type':fmt}
    if fmt == 'number': return 'number', {'type':'number'}
    if fmt == 'checkbox': return 'boolean', {'type':'checkbox'}
    if fmt == 'date': return 'datetime', {'type':'datetime' if spec.get('_requires_datetime') else 'date'}
    if fmt == 'objects': return 'array', {'type':'relation','config':{'multiple':True}}
    if fmt in ('select','multi_select'):
        opts=choice_options(spec.get('options') or [], slug)
        return 'array', {'type':'choice','options':opts,'config':{'multiple':fmt=='multi_select'}}
    return 'string', {'type':'longtext'}


class Engine(ResumeSupport):
    def __init__(self, source, target, inventory, plan, *, journal=None, check=lambda:None, progress=lambda message:None):
        self.source=source; self.target=target; self.inv=inventory; self.plan=plan
        self._property_choices={}
        self.sid = plan['source_space']['id']
        self.dest_sid = None
        self.col_cache={}; self.prop_cache={}; self.upload_cache={}; self.mapping={}; self.property_owner={}
        self.source_file_metadata_cache={}
        self._option_names={}
        self.source_file_dimensions={}
        self.link_file_types={}
        self.file_libraries={}
        self.existing_collections=set()
        self.memberships={}
        self.property_bindings={}
        self.written_properties={}
        self.created_columns=[]
        self.property_previews={}
        self.type_names={str(t.get('key')):t.get('name') for t in inventory['types']}
        # Le vocabulaire de la source sert aussi à choisir le glyphe du type
        # miroir : la mise en page déclarée parle quand le nom ne dit rien.
        self.type_layouts={str(t.get('key')):str(t.get('layout') or '') for t in inventory['types']}
        self.type_emojis={}
        # Nom déjà donné à un template, par clé de type source : un type qui a
        # plusieurs templates ne peut pas les nommer tous pareil.
        self.template_labels={}
        self.types=None
        self._bookmark_type=None
        self._bookmark_url=None
        self.native_bookmarks=set()
        self.type_warnings=set()
        self.type_mirror_detail=''
        self.source_views=SourceViews(source,self.sid,inventory)
        self.collection_documents={}
        self.view_reports=[]
        self.view_hosts={}
        self.widget_warnings = set()
        self.general_warnings = set()
        self.unavailable_files = set()
        self.files_degraded = False
        self.language=language(plan.get('language'))
        self.templates = Templates(self)
        self.type_defs={}; self.collection_reports=[]; self.results={}; self.report={'status':'running','objects':[],'errors':[], 'warnings':{},'created':{}}
        self.names={obj['id']:obj['name'] for obj in inventory['all']}
        self.init_resume(journal, check, progress)

    def finish_report(self, status=None, error=None):
        self.update_uncertain_report()
        counters=Counter(r['status'] for r in self.results.values())
        issues=Counter(issue for r in self.results.values() for issue in r['issues'])
        issues.update(issue for cr in self.collection_reports for issue in cr['issues'])
        issues.update(self.widget_warnings)
        issues.update(self.general_warnings)
        issues.update(self.templates.warnings)
        issues.update(self.type_warnings)
        if error:
            self.report['errors'].append(str(error))
        self.report['status']=status or ('done' if not counters['error'] and not counters['partial'] and not self.widget_warnings and not self.general_warnings and not self.templates.warnings and not self.type_warnings else 'partial')
        self.report.update(source='anytype',source_space=self.sid,target_space=self.dest_sid)
        self.report['objects']=[{'name':r['name'],'source_id':oid,'target_id':r['target_id'],
                                 'object_type':self._source_entries.get(oid,{}).get('type','page'),
                                 'reused':bool(r.get('reused')),'status':r['status'],'reason':r['reason'],
                                 'issues':sorted(r['issues']),'errors':r['errors']}
                                for oid,r in self.results.items()]
        self.report['warnings']=dict(issues)
        self.report['source_type_definitions']=deepcopy(self.type_defs)
        self.report['views']=self.view_reports
        self.report['collections']=self.collection_reports
        self.report['totals']={'imported':counters['imported'],'partial':counters['partial'],
                               'error':counters['error'] + counters['pending'] + counters['created'],
                               'total':len(self.results)}
        return self.report

    def emit(self, event, **data):
        self.check()
        return {'event':event, **data}

    def warn(self, oid, message): self.results[oid]['issues'].add(message)

    def write_property(self, *args):
        return self.resume_write_property(set_column_value, *args)

    def write_body(self, *args):
        return self.resume_write_body(set_markdown, *args)

    def remove_import_artifacts(self, documents, vocabulary):
        """Drop Anytwo columns that only mirror Anytype import bookkeeping.

        Deletion eligibility is never inferred from a display name: a column
        is only removed when this import created it and its exact source
        property identity is a verified system field. Columns created by this
        import are tracked in `created_columns` with their source key.
        """
        artifacts = {}
        for doc in documents:
            artifacts.update(import_artifacts(doc, vocabulary))
        if not artifacts: return []
        template_settings = {key for key in artifacts.values()
                             if _normalized_key(key).startswith('template_')
                             or _normalized_key(key) in TEMPLATE_SETTING_KEYS}
        if template_settings:
            self.report.setdefault('template_settings_not_translated', []).extend(sorted(template_settings))
        identities = {str(key).casefold() for key in artifacts.values()}
        removed = []
        for column in self.created_columns:
            source = str(column.get('source_key') or '').casefold()
            if not source or source not in identities: continue
            cid = column['collection_id']; prop_id = column['property_id']
            try:
                delete_column(self.target, self.dest_sid, cid, prop_id)
            except (APIError, ValueError, TypeError) as exc:
                self.report.setdefault('artifact_warnings', []).append(
                    f'Bookkeeping column “{column["label"]}” not removed: {exc}')
                continue
            removed.append({'name': column['label'], 'collection_id': cid, 'property_id': prop_id})
        return removed

    def import_widgets(self, entries, docs):
        from anytwo_backend import add_overview_widgets

        collections = {key.removeprefix('collection:'): cid for key, cid in self.col_cache.items()
                       if key.startswith('collection:')}
        pages = {}
        for source_id, item in entries.items():
            target = self.mapping.get(source_id)
            doc = docs.get(source_id, {})
            if (target and not is_conversation(item) and not is_bookmark(item, doc)
                    and item.get('type') not in (FILE_TYPES | {'set', 'query', 'object_type', 'template'})
                    and item.get('layout') not in FILE_TYPES
                    and 'query_source' not in doc and doc.get('kind') != 'object_type' and not is_template(doc)):
                pages[source_id] = target
        chats={oid:r['target_id'] for oid,r in self.results.items() if self._source_entries.get(oid,{}).get('type')=='chat' and r.get('target_id')}
        if not pages and not collections and not chats:
            return []
        read_widgets = getattr(self.source, 'widgets', None)
        if read_widgets is None:
            return []
        try:
            source_widgets = read_widgets(self.sid)
        except APIError as exc:
            self.widget_warnings.add('Anytype widgets not read: '+str(exc))
            return []

        widgets = {}
        for row in source_widgets:
            source_id = row.get('target')
            if not isinstance(source_id, str) or not source_id or source_id.startswith('_'):
                continue
            if row.get('kind') == 'section' or row.get('type') == 'section' or row.get('layout') == 'section':
                continue
            if source_id in collections:
                kind, target = 'collection', collections[source_id]
            elif source_id in chats:
                kind,target='object',chats[source_id]
            elif source_id in pages:
                kind, target = 'object', pages[source_id]
            else:
                continue
            # Shared widgets precede personal ones. Keep the first occurrence
            # when both scopes pin the same target to the shared Overview.
            widgets.setdefault((kind, target), {
                'source_id': source_id, 'target_id': target, 'kind': kind,
                'layout': 'link' if source_id in chats or row.get('layout') == 'link' else 'views',
            })
        if not widgets:
            return []
        try:
            return add_overview_widgets(self.target, self.dest_sid, list(widgets.values()))
        except (APIError, KeyError, TypeError, ValueError) as exc:
            self.widget_warnings.add('Overview widgets not confirmed: '+str(exc))
            return []

    def import_favorites(self, entries, *, write=True):
        """Star in Anytwo what the source had starred, at the account level.

        Favourites are not a property of the imported space: they are a list
        of the account, shared by every space. Only an object that really
        entered the import can be starred, and the count the source announced
        goes to the report either way — with the option off, the dry run and
        the report still say how many the source held.
        """
        from anytwo_backend import add_account_favorites

        read_starred = getattr(self.source, 'starred', None)
        if read_starred is None:
            return []
        try:
            starred = read_starred(self.sid)
        except APIError as exc:
            self.general_warnings.add('Favourites of the source not read: '+str(exc))
            return []
        self.report['favorites_announced'] = len(starred)
        wanted = []
        for source_id in starred:
            target = self.mapping.get(source_id)
            if not target:
                continue
            item = entries.get(source_id) or self._source_entries.get(source_id) or {}
            wanted.append({'source_id': source_id, 'target_id': target,
                           'name': str(item.get('name') or '')})
        if not wanted or not write:
            return []
        try:
            return add_account_favorites(self.target, self.dest_sid, wanted)
        except (APIError, KeyError, TypeError, ValueError) as exc:
            self.general_warnings.add('Favorites not carried over: '+str(exc))
            return []

    def file_transferred(self, fid):
        """True when this file already travelled, in this run or a previous one."""
        if (self.dest_sid, fid) in self.upload_cache:
            return True
        return bool(self.journal.get('files', fid)) if self.journal else False

    def file_owner(self, fid):
        """The imported object this source file belongs to, or None.

        Anytype records, on the file object itself, which objects link to it
        (`backlinks`) and in which object it was uploaded. The first one that
        was imported as an ordinary object is the owner.
        """
        try:
            detail = self.source.object_detail(self.sid, fid)
        except (APIError, AttributeError, ValueError, TypeError):
            return None
        props = detail.get('properties') if isinstance(detail, dict) else None
        if not isinstance(props, dict):
            return None
        rows = getattr(self.templates, 'rows', {}) or {}
        for field in FILE_OWNER_PROPERTIES:
            values = props.get(field)
            values = values if isinstance(values, list) else [values]
            for value in values:
                if isinstance(value, dict):
                    value = value.get('id') or value.get('object_id')
                if (isinstance(value, str) and value in self.mapping and value in self.results
                        and value not in rows and value not in self.collection_documents
                        and self.results[value].get('target_id')):
                    return value
        return None

    def reattach_file(self, row):
        """Put a file the sweep found back into the object that owns it."""
        if not self.plan.get('files') or self.files_degraded:
            return False
        fid = row['id']
        owner = self.file_owner(fid)
        if not owner:
            return False
        result = self.results[owner]
        try:
            uri = self.add_file(owner, fid, row.get('name') or '', None)
        except (FileUnavailable, APIError) as exc:
            result['issues'].add('File not recovered: ' + str(row.get('name') or fid)[:80])
            return False
        label = getattr(uri, 'name', '') or row.get('name') or fid
        markup = (image_markdown(uri, label) if str(getattr(uri, 'mime', '')).startswith('image/')
                  else file_html(uri, label))
        try:
            append_markdown(self.target, self.dest_sid, result['target_id'], markup)
        except APIError as exc:
            result['issues'].add('File attached but not shown in the body: ' + str(exc))
        self.report.setdefault('reattached_files', []).append(
            {'source_id': fid, 'name': label, 'object_id': owner,
             'target_id': str(uri).rsplit('/', 1)[-1]})
        return True

    def import_orphan_files(self):
        """Bring down the source files that no imported object points at.

        A file reaches the destination today only because a block, a
        property, an icon or a cover names it. Everything else stays in the
        source without a word: measured on 2026-12-31, a space of 985
        objects holds 3305 file objects, and a faithful import of it moved
        2528. The rest are gathered on one destination page, because in
        Anytwo a file always belongs to an object.

        Only a whole-space import may call a file orphaned: under a
        collection, a type or an object selection, a file left behind was
        simply not selected.
        """
        if not self.plan.get('files'):
            return []
        if (self.plan.get('selection') or {}).get('kind') != 'space':
            return []
        read_files = getattr(self.source, 'file_objects', None)
        if read_files is None:
            return []
        try:
            rows = read_files(self.sid)
        except APIError as exc:
            self.general_warnings.add('Files without an object not listed: '+str(exc))
            return []
        self.report['orphan_files_announced'] = len(rows)
        pending = [row for row in rows if row.get('id') and not self.file_transferred(row['id'])]
        # A file that an imported object points at is not an orphan: it goes
        # into that object, and only the rest reaches the page of its own.
        pending = [row for row in pending if not self.reattach_file(row)]
        self.report['orphan_files_pending'] = len(pending)
        # A file is called orphaned only against the objects that finished.
        # An import cut short — a timeout on the local API — leaves objects
        # unimported, and a file of theirs has no owner to go back into yet.
        unfinished = sum(1 for oid, row in self.results.items()
                         if oid != 'orphan-files'
                         and str(row.get('status') or '') in ('pending', 'partial', 'error'))
        self.report['orphan_files_unfinished_owners'] = unfinished
        if pending and unfinished:
            self.general_warnings.add(
                'Files without an object: ' + str(unfinished) + ' object(s) did not finish, '
                'so a file of theirs is listed here instead of inside them; '
                'resume the import to put them back')
        if not pending or not self.plan.get('orphan_files', True):
            # With the option off the count is still reported: the dry run and
            # the report say how many the source holds without writing one.
            return []
        key = 'orphan-files'
        name = page_text('label.orphan_files')
        self.results[key] = {'name': name, 'source_id': key, 'target_id': None,
                             'reason': ['Source files without an imported object'],
                             'issues': set(), 'errors': [], 'status': 'pending'}
        self._source_entries[key] = {'id': key, 'name': name, 'type': 'page'}
        self._source_docs[key] = {'id': key, 'name': name, 'blocks': []}
        try:
            self.mapping[key] = self.create_once(
                'objects', key, lambda: create_object(self.target, self.dest_sid, name, []),
                request=self.page_creation_request(name, []))
        except APIError as exc:
            self.results.pop(key, None)
            self.general_warnings.add('Page for the files without an object not created: '+str(exc))
            return []
        result = self.results[key]
        result['target_id'] = self.mapping[key]
        result['status'] = 'created'
        self.prepare_page(key)
        if key in self._skip:
            return self.report.get('orphan_files', [])
        imported = []
        for index, row in enumerate(pending, 1):
            self.check()
            if index == 1 or index % 25 == 0:
                self.progress(f'Files without an object: {index}/{len(pending)}…')
            try:
                uri = self.add_file(key, row['id'], row.get('name') or '', None)
            except (FileUnavailable, APIError) as exc:
                result['issues'].add('File without an object not retrieved: '
                                     + str(row.get('name') or row['id'])[:80])
                self.report.setdefault('orphan_files', []).append(
                    {'source_id': row['id'], 'name': row.get('name') or '',
                     'target_id': None, 'status': 'error', 'error': str(exc)})
                if self.files_degraded:
                    break
                continue
            label = getattr(uri, 'name', '') or row.get('name') or row['id']
            entry = {'source_id': row['id'], 'name': label,
                     'target_id': str(uri).rsplit('/', 1)[-1], 'status': 'imported',
                     'markdown': file_html(uri, label)}
            imported.append(entry)
            self.report.setdefault('orphan_files', []).append(
                {field: entry[field] for field in ('source_id', 'name', 'target_id', 'status')})
        if imported:
            intro = page_text('label.orphan_files_intro', count=len(imported))
            blocks = [entry['markdown'] for entry in imported]
            for start in range(0, len(blocks), 50):
                chunk = '\n\n'.join(([intro] if start == 0 else []) + blocks[start:start+50])
                try:
                    if start == 0:
                        self.write_body(self.target, self.dest_sid, self.mapping[key], chunk)
                    else:
                        append_markdown(self.target, self.dest_sid, self.mapping[key], chunk)
                except APIError as exc:
                    result['errors'].append('List of the files without an object: '+str(exc))
                    break
        result['status'] = 'partial' if result['errors'] or result['issues'] else 'imported'
        self.checkpoint_page(key)
        return self.report.get('orphan_files', [])

    def col(self, key, name, existing=None, icon=None):
        if key in self.col_cache:
            if existing and existing!=self.col_cache[key]:
                raise APIError('Collection mapping differs from the saved resume state: choose the previous destination or another space.')
            return self.col_cache[key]
        if existing:
            cid=existing
            self.existing_collections.add(cid)
            self.dress_existing_collection(cid, key, name)
            if self.journal:
                self.journal.put('create:collections', key, {'state':'done','value':cid})
        else:
            mark=icon if icon is not None else self.collection_icon(key,name)
            cid=self.create_once('collections', key, lambda:create_collection(self.target,self.dest_sid,name,slug(name,key),icon=mark))
            self.report['created'].setdefault('collections',[]).append(name)
            self.report['created'].setdefault('collection_details',[]).append({'id':cid,'name':name})
        self.col_cache[key]=cid
        return cid

    def type_icon(self, key, name=''):
        """Icon envelope of the destination type, for its own template.

        The glyph the type was created with, when the mirror kept one;
        otherwise the glyph this import would have chosen for it, so an
        adopted type and a type imported as pages still hand a mark to
        their template instead of a blank square.
        """
        text=str(key or '')
        row=self.mirror_row(text)
        glyph=str(row.get('glyph') or '')
        if not glyph:
            label=str(name or self.type_names.get(text) or text)
            glyph=glyph_for(text, label, str(self.type_layouts.get(text) or ''))
        return icon_cid(glyph) if glyph else ''

    def dress_app_collections(self):
        """Give every mini-app collection of the destination its own glyph.

        The import sets the apps up itself, and they install Projects,
        Areas, People, Organisations, Contact and Bookmark folders with no
        icon at all. Dressing only the ones the import fills left the
        sidebar half arranged: an import that recreates the source type
        Projeto never files anything in Projects, so that square stayed
        empty while People and Organisations were dressed. An icon the
        space already carries is never replaced.
        """
        if not self.plan.get('collection_icons', True):
            return []
        dressed = []
        for xkey, glyph in sorted(APP_COLLECTION_GLYPHS.items()):
            row = (self.app_collections or {}).get(xkey) or {}
            cid = str(row.get('id') or '')
            if not cid:
                continue
            try:
                if dress_collection(self.target, self.dest_sid, cid, icon_cid(glyph)):
                    dressed.append(str(row.get('name') or xkey))
            except (APIError, TypeError, ValueError, KeyError) as exc:
                self.general_warnings.add('Icon not added to the collection “' + str(xkey)
                                          + '”: ' + str(exc))
        return dressed

    def dress_existing_collection(self, cid, key, name):
        """A destination collection the import fills, but without an icon.

        A collection the space already had is never renamed and never
        refilled by the import. An empty icon is not a choice it made,
        though: the mini apps install Projects, People, Organisations,
        Contact, Areas and Bookmark folders with none, and the sidebar
        then shows a row of identical squares next to the collections
        this import created with their glyph.
        """
        if not self.plan.get('collection_icons', True):
            return False
        xkey = next((x for x, row in (getattr(self, 'app_collections', {}) or {}).items()
                     if str((row or {}).get('id') or '') == str(cid)), '')
        glyph = APP_COLLECTION_GLYPHS.get(str(xkey).casefold())
        mark = icon_cid(glyph) if glyph else self.collection_icon(key, name)
        try:
            return dress_collection(self.target, self.dest_sid, cid, mark)
        except (APIError, TypeError, ValueError, KeyError) as exc:
            self.general_warnings.add('Icon not added to the collection “' + str(name)
                                      + '”: ' + str(exc))
            return False

    def collection_icon(self, key, name):
        """Icon envelope for a collection this import creates.

        A collection of a type wears that type's glyph — the two are read
        side by side in the sidebar. A collection that mirrors one of the
        source keeps the library glyph unless its own name says more; its
        source emoji, when it has one, replaces the glyph later in the same
        field. A collection the destination already had is never touched.
        """
        text=str(key or '')
        if text.startswith('type:'):
            return self.type_icon(text[5:], name)
        glyph=glyph_for('', str(name or ''), 'collection')
        return icon_cid(glyph) if glyph else ''

    def register_source_collections(self, docs):
        """Resolve structural collection references before creating page objects."""
        for source_id, doc in list(docs.items()):
            candidates = [(source_id, doc)]
            for block in doc.get('blocks') or []:
                if not isinstance(block, dict) or block.get('type') != 'dataview' or not block.get('object_id'):
                    continue
                try:
                    host, _, _ = self.source_views.resolve(doc, block)
                    candidates.append((block['object_id'], host))
                except (APIError, UnsupportedView, ValueError, KeyError, TypeError):
                    continue
            for ref, host in candidates:
                if host.get('type') != 'collection' and host.get('type_internal_key') != 'collection':
                    continue
                self.collection_documents.setdefault(ref, host)
                name = (host.get('properties') or {}).get('name') or self.names.get(ref) or 'Collection Anytype'
                self.mapping[ref] = self.col('collection:'+ref, name)
                if self.journal:self.journal.put('references', ref, self.mapping[ref])
                self.names[ref] = name
                if not any(row.get('source_id') == ref for row in self.collection_reports):
                    self.collection_reports.append({'source_id':ref, 'name':name, 'issues':[]})

    def type_mapping(self, key):
        """La ligne que l'écran a envoyée pour ce type source, sinon rien."""
        return next((x for x in (self.plan['target'].get('type_mappings') or [])
                     if x.get('key')==key), None) or {}

    def wants_type_collection(self, key):
        """La case « créer aussi la collection », cochée sur la ligne du type."""
        return bool(self.type_mapping(key).get('type_collection'))

    def type_label(self, key, name=''):
        """Le nom du type tel qu'il naît dans Anytwo, pas celui de la source.

        L'écran a pu le renommer ou adopter un type que l'espace avait déjà :
        la collection jumelle et le template portent ce nom-là, sans quoi ils
        mentent tous les deux sur le bouton de création.
        """
        typmap = self.type_mapping(key)
        mode = str(typmap.get('type_mode') or '')
        for candidate in (self.mirror_row(key).get('name'),
                          typmap.get('type_name') if mode=='rename' else '',
                          typmap.get('type_target_name') if mode=='existing' else '',
                          self.type_names.get(key), name, key):
            text = str(candidate or '').strip()
            if text:
                return text
        return str(key)

    def template_label(self, key, source_name=''):
        """The name of a template: the name of its type, as born in Anytwo.

        The client shows the template's name behind the create button. One
        template per type is imported (see Templates.keep_one_per_type), so
        it simply carries the type's name — never "Template Anytype" nor the
        name of the source template.
        """
        label = self.type_label(key, source_name)
        self.template_labels.setdefault(str(key), [label])
        return label

    def type_column(self, key, name, *, force=False):
        typmap = self.type_mapping(key)
        if typmap.get('collection_mode')=='existing':
            existing = typmap.get('collection_id')
            xkey = str(typmap.get('collection_xkey') or '').casefold()
            if xkey:
                # A mini app collection (Projects, People…): its id is known
                # only once the import has set the app up in this space.
                found = (getattr(self,'app_collections',{}) or {}).get(xkey) or {}
                existing = found.get('id') or existing
                if not existing:
                    self.type_warnings.add('Collection "'+str(typmap.get('collection_name') or xkey)
                                           +'" not found in the destination: a collection of that name is created')
            return self.col('type:'+key, typmap.get('collection_name') or name, existing or None)
        # La case cochée sur la ligne du type demande une collection portant le
        # nom du type : elle passe avant le repli, et le nom ne se discute pas.
        if typmap.get('type_collection'):
            return self.col('type:'+key, self.type_label(key, name))
        if typmap.get('collection_mode')=='create':
            return self.col('type:'+key, typmap.get('collection_name') or name)
        if typmap.get('collection_mode')=='none' and not force:
            return None
        # Le repli porte le nom du type tel qu'il naît ici : une collection
        # « Tarefa » pleine d'objets Task ne dirait pas la vérité.
        return self.col('type:'+key, self.type_label(key, name) if force else name)

    def mirror_state(self):
        """« ok », « absent » ou « off » — jamais une exception qui coûte l'import.

        Une destination plus ancienne que ce code, ou injoignable, n'est pas
        une faute de l'utilisateur : le miroir se tait, l'import continue
        exactement comme avant, et le rapport dit pourquoi.
        """
        if not self.types:
            return 'off'
        try:
            state=self.types.state()
        except (APIError,TypeError,ValueError,KeyError) as exc:
            self.type_mirror_detail=str(exc)
            self.types=None
            return 'absent'
        if state!='ok' and not self.type_mirror_detail:
            self.type_mirror_detail=self.types.detail
        return state

    def mirror_type(self, key, name='', *, bookmark=False):
        """Handle of the destination type for a source object, else "page".

        Les routes de l'espace cible ne résolvent un type que par son
        identifiant : seuls les types du noyau ont un xKey qui lui est égal,
        et un xKey mirroir y reçoit « type not found ». L'identifiant voyage
        donc jusqu'à la création de l'objet, le xKey ne servant que de repli
        quand la réponse du serveur ne porte pas d'identifiant.
        """
        key=str(key or 'page')
        # A bookmark follows the type row of the screen like any other object
        # (Mini app · Bookmarks, a new type, Page). Only an import planned
        # without a decision for its type keeps the old page-with-a-link.
        decided=bool(self.type_mapping(key).get('type_mode'))
        if (bookmark and not decided) or self.mirror_state()!='ok':
            return 'page'
        try:
            row=self.types.ensure(key, name or self.type_names.get(key) or key,
                                  layout=self.type_layouts.get(key,''),
                                  emoji=self.type_emojis.get(key,''))
        except (APIError,TypeError,ValueError,KeyError) as exc:
            self.type_warnings.add('Type “'+str(name or key)+'” not created in Anytwo: '+str(exc))
            return 'page'
        row=row or {}
        return str(row.get('id') or '') or str(row.get('xkey') or '') or 'page'

    def bookmark_type(self, force=False):
        """The native bookmark type of the destination, installed on demand.

        A source bookmark IS a bookmark: the destination draws its card from
        the URL and the favicon, which a page never does. The type belongs
        to the Bookmarks module, so a space that does not carry it is asked
        once to install it. A build or a space that refuses keeps exactly
        the titled link of before.
        """
        if self._bookmark_type is not None:
            return self._bookmark_type or None
        self._bookmark_type = ''
        if self.types is None or not (force or self.plan.get('native_bookmarks', True)):
            self._bookmark_type = None
            return None
        try:
            native = self.types.existing().get('xkey:bookmark')
            if native:
                self._bookmark_type = str(native.get('id') or 'bookmark')
                return self._bookmark_type
        except APIError as exc:
            self.general_warnings.add('Types of the destination space not read: '+str(exc))
            return None
        try:
            self.create_once('modules', 'bookmarks',
                             lambda: target_write(self.target, '/catalog/bookmarks/setup',
                                                  {'spaceId': self.dest_sid}))
            self.types._existing = None
            found = self.types.existing().get('xkey:bookmark')
        except (APIError, TypeError, ValueError, KeyError) as exc:
            self.general_warnings.add('Bookmarks app not installed in the destination space: '+str(exc))
            return None
        if not found:
            self.general_warnings.add('Bookmark type unavailable: bookmarks imported as pages')
            return None
        self._bookmark_type = str(found.get('id') or 'bookmark')
        return self._bookmark_type

    def relax_single_relation(self, owner, pid):
        """Let a relation column hold the several values the source stored."""
        kind,handle=owner_path(owner)
        target_write(self.target,
                     f'/spaces/{_segment(self.dest_sid)}/{kind}/{handle}/properties/{_segment(pid)}',
                     {'set': {'xFormat.config.multiple': True}}, method='PATCH')

    def bookmark_url_property(self):
        """Owner and column id for the URL of a native bookmark.

        Measured against the destination: a property write names its owner
        by identifier — the xKey « bookmark » is not one of the object's
        members, and the write was refused for every imported bookmark —
        and names the column by its own id, never by its key. Both are read
        once from the type the import adopted.
        """
        if self._bookmark_url is not None:
            return self._bookmark_url
        self._bookmark_url=('','')
        handle=self.bookmark_type()
        if not handle:
            return self._bookmark_url
        owner='type:'+str(handle)
        try:
            columns=list_columns(self.target,self.dest_sid,owner)
        except (APIError,TypeError,ValueError,KeyError) as exc:
            self.general_warnings.add('Bookmark URL column not read: '+str(exc))
            return self._bookmark_url
        for column in columns:
            keys={str(column.get(field) or '').casefold()
                  for field in ('xKey','x_key','key','handle')}
            if 'url' in keys and column.get('id'):
                self._bookmark_url=(owner,str(column['id']))
                break
        if not self._bookmark_url[1]:
            self.general_warnings.add('Bookmark type without a URL column in the destination')
        return self._bookmark_url

    def mirror_row(self, key):
        """La ligne du type miroir — son nom choisi, son mode, son adoption."""
        return (self.types.rows.get(str(key or '')) if self.types else None) or {}

    def mirror_handle(self, key):
        """Handle of the destination type, for its default template.

        Même règle que pour la création : l'identifiant d'abord, le xKey
        seulement en repli, sans quoi le défaut n'atteint jamais le type.
        """
        row=(self.types.rows.get(str(key or '')) if self.types else None) or {}
        return str(row.get('id') or row.get('xkey') or '')

    def type_owner(self, key):
        """The mirrored type as the owner of its own columns, or None.

        Measured against the destination: a type carries properties in its
        own right, so the twin collection the importer used to mint for
        every source type was a place, not a need. The collection stays
        where a view requires one — an inline view reads a collection and
        nothing else — and a build that refuses columns on a type falls back
        to exactly the behaviour of before, once, for the whole import.
        """
        key=str(key or '')
        if not key or self.types is None or not self.plan.get('type_properties',True):
            return None
        if self.mirror_state()!='ok' or not self.types.rows.get(key):
            return None
        try:
            return self.types.owner(key)
        except (APIError,TypeError,ValueError,KeyError) as exc:
            self.type_warnings.add('Columns carried by the type unavailable: '+str(exc))
            return None

    def lift_titles(self, entries, docs):
        """Give a nameless source object the title the source displays.

        The Note layout of Anytype has no name field: its first block is the
        title, and every client shows it as one. Imported untouched, the
        object arrives as "(Sans titre)" with that line repeated inside the
        body. Nothing is invented here — the line is moved, not copied, and
        an object the source really named is never touched.
        """
        lifted = []
        for oid, obj in entries.items():
            doc = docs.get(oid)
            if not isinstance(doc, dict) or not untitled(obj.get('name')):
                continue
            source_name = (doc.get('properties') or {}).get('name')
            if isinstance(source_name, str) and source_name.strip():
                continue
            title, blocks = lifted_title(doc)
            if not title:
                continue
            doc['blocks'] = blocks
            obj['name'] = title
            self.names[oid] = title
            if oid in self.results:
                self.results[oid]['name'] = title
            lifted.append({'source_id': oid, 'name': title})
        if lifted:
            self.report['lifted_titles'] = lifted
        return lifted

    def relation_target(self, source_key, source_name=''):
        """The destination handle a relation column is allowed to point at.

        Measured against the destination: a restriction names its targets
        by xKey, never by identifier — the native `parent` of the Tasks app
        holds `['project','area']` and the `folder` of a bookmark holds
        `['bookmark_folder']`. The import wrote the identifier of the twin
        collection instead, which the client resolves to nothing, and since
        the columns moved onto the type it wrote nothing at all: “Área”,
        “Projeto”, “Objetivo” and “Responsáveis” all arrived unrestricted.
        The mirrored type comes first, because the imported objects carry
        it; the collection of the type is the fallback for a source type
        imported as pages.
        """
        key = str(source_key or '')
        row = self.mirror_row(key)
        xkey = str(row.get('xkey') or '')
        if not xkey and row.get('id'):
            xkey = self.destination_type_xkey(str(row['id']))
        if xkey:
            return xkey
        cid = self.col_cache.get('type:' + key)
        return self.destination_collection_xkey(cid) if cid else ''

    def destination_type_xkey(self, handle):
        """xKey of a destination type read once, identifier as the fallback."""
        cache = getattr(self, '_type_xkeys', None)
        if cache is None:
            self._type_xkeys = cache = {}
        if handle not in cache:
            try:
                from anytwo_backend import type_record
                record = type_record(self.target, self.dest_sid, handle)
            except (APIError, TypeError, ValueError, KeyError):
                record = {}
            cache[handle] = str(record.get('xKey') or record.get('x_key') or '')
        return cache[handle]

    def destination_collection_xkey(self, cid):
        """xKey of a destination collection read once, empty when unreadable."""
        cache = getattr(self, '_collection_xkeys', None)
        if cache is None:
            self._collection_xkeys = cache = {}
        if cid not in cache:
            try:
                from anytwo_backend import collection_record
                record = collection_record(self.target, self.dest_sid, cid)
            except (APIError, TypeError, ValueError, KeyError):
                record = {}
            cache[cid] = str(record.get('xKey') or record.get('x_key') or '')
        return cache[cid]

    def property(self, cid, name, fmt, value, issues, metadata, override=None, source_key=None):
        kind, form = override if override else column_shape(fmt, value, issues)[:2]
        meta=metadata.get(name.casefold(), {})
        saved=json.loads((form.get('any2any') or {}).get('sourceSettings') or '{}')
        restrictions=saved.get('object_types') or []
        if restrictions and fmt=='objects':
            targets=[];missing=[]
            for source_type in restrictions:
                restricted_key=str(source_type).removeprefix('type-').removeprefix('ot-')
                typ=next((t for t in self.inv['types'] if restricted_key in (t['key'],t.get('id'),t['name'])),None)
                handle=self.relation_target(typ['key'] if typ else restricted_key,
                                            (typ or {}).get('name') or restricted_key)
                if handle and handle not in targets:targets.append(handle)
                elif not handle:missing.append((typ or {}).get('name') or str(source_type))
            if targets:form={**form,'relation':{'targetTypes':targets}}
            if missing:
                issues.add(('Relation restriction partly reproduced for “' if targets else
                            'Relation restriction not reproduced for “')+name
                           +'”: source types with neither a destination type nor a collection: '
                           +', '.join(missing))
        form=enrich_descriptor({**meta, 'name':name, 'format':fmt}, form, issues)
        key=(cid,name.casefold(),kind,form.get('type') if isinstance(form,dict) else None,source_key)
        if key in self.prop_cache: return self.prop_cache[key]
        current = list_columns(self.target, self.dest_sid, cid)
        journal=getattr(self,'journal',None)
        identity=json.dumps([cid,source_key]) if source_key else None
        known=getattr(self,'_column_ids',None)
        if known is None:self._column_ids=known={}
        saved_column=known.get(identity) if identity else None
        if saved_column:
            column=next((p for p in current if p['id']==saved_column['target']),None)
            if column is None:raise APIError('Destination property deleted since import: no replacement property created automatically')
            if column.get('kind')!=kind or (column.get('xFormat') or form).get('type')!=form.get('type'):
                raise APIError('Destination property format changed since import: value preserved')
            self.prop_cache[key]=(str(column['id']),column.get('xFormat') or form)
            return self.prop_cache[key]
        choices=getattr(self,'_property_choices',{}).get(cid)
        from property_matching import identity as choice_identity, compatible, suffix
        choice_key=choice_identity(source_key,name,kind,form)
        chosen=choices.get(choice_key) if choices is not None else None
        if chosen is not None:
            candidate=next((p for p in current if str(p['id'])==chosen),None)
            if candidate is None or str(candidate.get('name') or '').casefold()!=name.casefold() or not compatible(kind,form,candidate):
                raise APIError('The chosen target property has changed: check mappings before resuming.')
        for p in current:
            if choices is not None and str(p['id'])!=chosen:continue
            if identity and any(row['owner']==cid and row['target']==p['id'] and other!=identity
                                            for other,row in known.items()):continue
            if str(p.get('name') or '').casefold()==name.casefold() and p.get('kind')==kind and (not p.get('xFormat') or p.get('xFormat',{}).get('type')==form.get('type')):
                existing_form=p.get('xFormat') or form
                if existing_form.get('config',{}) != form.get('config',{}):
                    issues.add(f'Settings of the existing property “{name}” differ: kept unchanged')
                for option_key,option in form.get('options',{}).items():
                    same=next((v for v in existing_form.get('options',{}).values() if v.get('name')==option.get('name')),None)
                    if same and option.get('color') and same.get('color')!=option['color']:
                        issues.add(f'Different color for “{option["name"]}” in the existing property “{name}”: kept')
                self.prop_cache[key]=(str(p['id']),existing_form)
                if identity:
                    known[identity]={'owner':cid,'source':source_key,'target':str(p['id'])}
                    if journal:journal.put('columns',identity,known[identity])
                return self.prop_cache[key]
        # Explicitly declined matches in an existing collection need a distinct
        # label; newly created collections retain all original homonyms.
        if choices is not None:name=suffix(name,current)
        # Display names are source data, not identities: homonyms stay unchanged.
        operation=lambda:add_column(self.target,self.dest_sid,cid,name,slug(name,(cid,name,fmt,source_key)),kind,form)
        pid=self.create_once('columns',identity,operation) if journal and identity else operation()
        if identity:
            known[identity]={'owner':cid,'source':source_key,'target':pid}
            if journal:journal.put('columns',identity,known[identity])
        # Track the exact source identity so cleanup can never match a label.
        if source_key:
            self.created_columns.append({'source_key':source_key,'collection_id':cid,
                                         'property_id':pid,'label':name})
        self.prop_cache[key]=(pid,form)
        return self.prop_cache[key]


    def option_name(self, option_id):
        """The name the source gives an option read as a raw id.

        A select value comes back as an option id from the detailed read.
        The vocabulary lists option names without ids, so nothing in it can
        match: only the option object itself names it. Empty when the source
        cannot name it — the caller drops the value rather than invent one.
        """
        cached = self._option_names.get(option_id)
        if cached is not None:
            return cached
        name = ''
        try:
            doc = self.source.object_detail(self.sid, option_id)
        except (APIError, ValueError, TypeError, KeyError):
            doc = None
        if isinstance(doc, dict):
            row = doc.get('object') if isinstance(doc.get('object'), dict) else doc
            candidate = row.get('name')
            if not candidate and isinstance(row.get('properties'), dict):
                candidate = (row['properties'] or {}).get('name')
            if isinstance(candidate, dict):
                candidate = candidate.get('text') or candidate.get('value')
            candidate = str(candidate or '').strip()
            if candidate and not opaque_identifier(candidate):
                name = candidate
        self._option_names[option_id] = name
        return name


    def option_values(self, value, label, issues):
        """Tag values named by the source, with the unnamed ones dropped."""
        values = value if isinstance(value, list) else [value]
        named = []
        for item in values:
            if not isinstance(item, str) or not opaque_identifier(item):
                named.append(item)
                continue
            resolved = self.option_name(item)
            if resolved:
                named.append(resolved)
            else:
                issues.add(f'Option of \u201c{label}\u201d that the source does not name ignored')
        if not isinstance(value, list):
            return named[0] if named else ''
        return named


    def inline_scope(self, source_id, block, source_ids, converter, issues):
        # A view is not a supertag. Reuse the actual source collection/type;
        # never manufacture one collection for each inline block.
        host,_,_=self.source_views.resolve(self.source_views.document(source_id),block)
        ref=block.get('object_id') or source_id
        if host.get('type')=='collection' or host.get('type_internal_key')=='collection' or (not block.get('object_id') and block.get('is_collection')):
            scope=self.col('collection:'+ref,self.names.get(ref) or (host.get('properties') or {}).get('name') or 'Collection Anytype')
        else:
            source=host.get('query_source')
            if host.get('kind')=='object_type':source={'types':[host.get('internal_key')]}
            if isinstance(source,dict) and source.get('properties') and not source.get('types'):
                # An Anytype set built on a relation — `type` above all — asks
                # for every object that carries it. Saying so in the page beats
                # the word "composite": the user can see which set it was.
                raise UnsupportedView('Anytype set built on the relation '
                    +', '.join('\u201c'+str(p)+'\u201d' for p in source['properties'])
                    +': the destination view reads a collection, and this one has no members of its own')
            if not isinstance(source,dict) or len(source.get('types',[]))!=1 or source.get('properties'):
                raise UnsupportedView('Composite inline view source cannot be represented without an artificial collection')
            key=str(source['types'][0]).removeprefix('type-').removeprefix('ot-')
            typ=next((t for t in self.inv.get('types',[]) if key in (t['key'],t.get('id'))),{})
            key=typ.get('key') or key
            scope=self.type_column(key,typ.get('name') or self.names.get(ref) or key)
            if not scope:raise UnsupportedView('Source type without a destination collection')
        included=[oid for oid in source_ids if oid in self.mapping]
        if scope in self.existing_collections:
            try:
                outside=local_get(self.target.port,f'/v1/spaces/{_segment(self.dest_sid)}/objects/query',
                    method='POST',body={'filter':{'$and':[{'any.collections':scope},
                        {'id':{'$nin':[self.mapping[oid] for oid in included]}}]},'limit':1})
            except (APIError,AttributeError) as exc:
                raise UnsupportedView('Cannot verify the scope of the existing destination collection: '+str(exc))
            if outside.get('records'):
                raise UnsupportedView('Existing destination collection contains documents outside the source scope: view not broadened')
        omitted=len(source_ids)-len(included)
        if omitted:issues.add(f'View limited to the imported scope: {omitted} source member(s) not imported')
        for oid in included:
            owned=self.memberships.setdefault(oid,set())
            if scope not in owned:
                add_membership(self.target,self.dest_sid,self.mapping[oid],scope)
                owned.add(scope)
        bindings={};mirrored={}
        names=list(dict.fromkeys(n for view in block.get('views',[]) for n in property_names(view)))
        # Every custom field belongs in the source collection, including fields
        # hidden by this particular view. Mirror values and descriptors together.
        for oid in included:
            for saved in self.written_properties.get(oid,{}).values():
                spec=saved.get('spec',{});name=str(spec.get('key') or spec.get('internal_key') or saved.get('label') or '')
                if not name:continue
                if name not in names:names.append(name)
        for name in names:
            if name.casefold()=='name':continue
            declared=next((v for v in block.get('properties',[]) if str(v.get('property','')).casefold()==name.casefold()),{})
            source_spec=converter.metadata.get(name.casefold()) or declared
            if creation_date_property(name, {**converter.metadata, name.casefold():source_spec}):
                # Native derived stamp: never create a collection column or try
                # to overwrite it with the source's historical timestamp.
                bindings[name.casefold()] = [('createdAt',
                    {'format':'date', 'name':source_spec.get('name') or 'Creation date'},
                    {'type':'datetime'})]
                issues.add('System creation date: native Anytwo field used; original source date not preserved')
                continue
            if name!='type':
                identity=str(source_spec.get('internal_key') or source_spec.get('key') or source_spec.get('id') or '')
                if identity and internal_record_property(identity):continue
            if source_spec.get('format') == 'files':
                continue
            candidates=[] if name=='type' else converter.bindings.get(name.casefold(),[])
            if included:
                owners={owner for oid in included for owner in self.memberships.get(oid,set())}
                owners.update(self.property_owner.get(oid) for oid in included)
                candidates=[c for c in candidates if c[0].split('.')[0] in owners or
                    any(c[0] in self.written_properties.get(oid,{}) for oid in included)]
            if candidates:
                identities={str(spec.get('internal_key') or spec.get('key') or spec.get('id') or name).casefold()
                            for _,spec,_ in candidates}
                if len(identities)>1:
                    # A view names its property by key. When that key is
                    # known, the bindings of the namesake source property
                    # are not candidates at all, and the view is built
                    # instead of being dropped as ambiguous — two views of
                    # the last import died on a second “prioridade”.
                    wanted=str(source_spec.get('internal_key') or source_spec.get('key') or source_spec.get('id') or '').casefold()
                    narrowed=[candidate for candidate in candidates
                              if str(candidate[1].get('internal_key') or candidate[1].get('key')
                                     or candidate[1].get('id') or '').casefold()==wanted] if wanted else []
                    if not narrowed:
                        raise UnsupportedView('Distinct source properties with the same name: '+name)
                    candidates=narrowed
                    identities={wanted}
                # One source property can be carried by several destination type
                # collections. They are storage locations, not distinct columns.
                preferred=next((c for c in candidates if c[0].split('.')[0]==scope),candidates[0])
                path,spec,form=preferred
                target_binding=next((mirrored[c[0]] for c in candidates if c[0] in mirrored),None)
                if target_binding is None:
                    if path.split('.')[0]==scope:target_binding=preferred
                    else:
                        kind=declared_column_shape({**spec,'format':spec.get('format') or 'text'})[0]
                        pid,actual=self.property(scope,str(spec.get('name') or name),spec.get('format') or 'text',None,issues,converter.metadata,
                            override=(kind,deepcopy(form)),
                            source_key=str(spec.get('internal_key') or spec.get('key') or spec.get('id') or '') or None)
                        target_binding=(scope+'.'+pid,spec,actual)
                    for oid in included:
                        values=[]
                        for source_path,source_spec,source_form in candidates:
                            saved=self.written_properties.get(oid,{}).get(source_path)
                            if saved is None:continue
                            value=deepcopy(saved['value'])
                            if source_spec.get('format') in ('select','multi_select'):
                                options=target_binding[2].get('options',{})
                                target_keys={v['name']:k for k,v in options.items()}
                                value=[target_keys[source_form['options'][k]['name']] for k in value]
                            if value not in values:values.append(value)
                        if len(values)>1:raise UnsupportedView('Conflicting values for the source property: '+name)
                        if values and target_binding[0] not in self.written_properties.get(oid,{}):
                            written=values[0]
                            if target_binding[1].get('format')=='objects':
                                written=relation_references(written,self.mapping)
                                if written is None:
                                    issues.add('Relation reference not imported: value skipped')
                                    continue
                            self.write_property(self.target,self.dest_sid,self.mapping[oid],scope,target_binding[0].split('.',1)[1],written)
                for source_path,_,_ in candidates:mirrored[source_path]=target_binding
                bindings[name.casefold()]=[target_binding]
                continue
            # System fields are absent from custom-property migration. Preserve
            # source values as ordinary scope columns instead of sorting on the
            # new import timestamps of the destination objects.
            found=[]
            for oid in included:
                doc=self.source_views.document(oid)
                value=source_value(doc,name,self.source_views.items.get(oid))
                if name == 'type' and value is not MISSING:
                    value = self.type_names.get(str(value)) or next(
                        (t.get('name') for t in self.inv['types'] if str(value) in (str(t.get('id')), str(t.get('key')))), str(value))
                if value is not MISSING:found.append((oid,value))
            declared=next((v for v in block.get('properties',[]) if str(v.get('property','')).casefold()==name.casefold()),{})
            spec=deepcopy(converter.metadata.get(name.casefold()) or declared)
            if name=='type':spec={'name':'Type','format':'text'}
            if not found and not spec:continue
            fmt=spec.get('format') or ('date' if name in ('created_date','last_modified_date','last_opened_date') else 'text')
            if name=='type':fmt='text'
            # A relation column only accepts an array of any:// URIs. When the
            # source value cannot be mapped, keep the value as text instead of
            # creating a relation column the destination will reject.
            references=[]
            if fmt=='objects':
                references=[mapped_relation(value,self.mapping) for _,value in found]
                if not found or not all(references):
                    issues.add(f'External reference in property “{name}” kept as text')
                    spec['format']='text';fmt='text';references=[]
            spec.update(format=fmt,name=spec.get('name') or name)
            kind,form=declared_column_shape(spec)
            if fmt=='date' and found and any(date_has_time(v) for _,v in found):
                form['type']='datetime'
            pid,actual=self.property(scope,spec['name'],fmt,found[0][1] if found else None,issues,converter.metadata,override=(kind,form),
                source_key=str(spec.get('internal_key') or spec.get('key') or spec.get('id') or '') or None)
            bindings[name.casefold()]=[(scope+'.'+pid,spec,actual)]
            for index,(oid,value) in enumerate(found):
                converted=references[index] if fmt=='objects' else column_shape(fmt,value,issues)[2]
                self.write_property(self.target,self.dest_sid,self.mapping[oid],scope,pid,converted)
        return scope,ViewConverter(bindings,converter.mapping,converter.type_collections,converter.metadata,anytype_controls=converter.anytype_controls)


    def convert_property_blocks(self, doc, source_id, issues):
        if getattr(self, 'destination_version', ()) < (0, 4, 1):
            return
        from inline_views import instance_id
        from native_blocks import envelope
        owners = self.memberships.get(source_id, set())
        system = {'creator':('author','Created by'), 'createdby':('author','Created by'),
                  'createddate':('createdAt','Creation date'), 'creationdate':('createdAt','Creation date'),
                  'lastmodifieddate':('modifiedAt','Last modified date'),
                  'lastmodifiedby':('modifiedBy','Last modified by')}
        for index, block in enumerate(doc.get('blocks') or []):
            if not isinstance(block, dict) or block.get('type') != 'property':
                continue
            key = str(block.get('key') or block.get('property') or '')
            aliases = doc.get('property_internal_keys') or {}
            internal = str(aliases.get(key) or key)
            candidates = {}
            for alias in (key, internal):
                for path, spec, _ in self.property_bindings.get(alias.casefold(), []):
                    owner, prop = path.split('.', 1)
                    if owner in owners:
                        candidates[path] = (owner, prop, spec.get('name') or key)
            if len(candidates) == 1:
                owner, prop, label = next(iter(candidates.values()))
            elif not candidates and (builtin := system.get(re.sub(r'[\s_-]+', '', internal.casefold()))):
                prop, label = builtin
                owner = 'any'
                issues.add('Built-in system property “'+label+'”: value computed by Anytwo on the imported page')
            else:
                continue
            oid = self.mapping[source_id]
            identity = instance_id(oid,'property:'+str(block.get('id') or index))
            block['markdown'] = envelope('property',identity,
                {'space':self.dest_sid,'object':oid,'owner':owner,'property':prop},
                re.sub(r'([\\`*_\[\]<>#])',r'\\\1',str(label)).replace('\n',' '))
            block['type'] = 'any2any_property'

    def convert_views(self, doc, target_id, converter, issues, source_id):
        doc=deepcopy(doc)
        collection_owner=source_id in self.collection_documents and self.col_cache.get('collection:'+source_id)==target_id
        if self.journal and collection_owner:
            previous=self.journal.get('collection-views',source_id)
            root=self.view_hosts.get(target_id)
            if previous is not None and (not root or self.view_state(root)!=previous):
                issues.add('Collection views changed since import: manual configuration preserved')
                return doc
        original_blocks=doc.get('blocks') or []
        blocks=[b for b in original_blocks if not isinstance(b,dict) or not is_recent_widget_block(b)]
        if doc.get('views') and not any(b.get('type')=='dataview' for b in blocks if isinstance(b,dict)):
            if len(blocks)==len(original_blocks):
                blocks=blocks+[{'type':'dataview','views':doc['views'],
                               'is_collection':doc.get('type_internal_key')=='collection' or doc.get('type')=='collection'}]
            else:
                doc.pop('views',None)
        for block_index,block in enumerate(blocks):
            if not isinstance(block,dict) or block.get('type')!='dataview': continue
            original=deepcopy(block)
            report={'source_id':source_id,'block_id':block.get('id'), 'source':original, 'status':'unsupported'}
            try:
                source_host,source_ids,views=self.source_views.resolve(doc,block)
                reference=block.get('object_id')
                block['views']=views
                table_key=instance_id(target_id,str(block.get('id') or block_index))
                if target_id != self.col_cache.get('collection:'+source_id):
                    scope,scoped_converter=self.inline_scope(source_id,block,source_ids,converter,issues)
                    self._extra_refs.setdefault(source_id,set()).update(source_ids)
                    records,failed=inline_records(scoped_converter,block,scope,table_key,issues,
                        native_layouts=getattr(self, 'destination_version', ()) >= (0, 3, 6))
                    view_id=self.view_hosts.get(target_id)
                    if view_id is None:
                        root=self.create_once('view-hosts', target_id, lambda:target_write(self.target,f'/spaces/{_segment(self.dest_sid)}/objects',{
                            'type':'dataview','initialProperties':{'dataview':{'host':target_id}}}),
                            request={'type':'dataview','host':target_id})
                        view_id=root.get('objectId')
                    if not view_id:raise APIError('View object created without an identifier')
                    modify_records(self.target,self.dest_sid,view_id,'dataviews',[
                        {'id':table_key,'name':block.get('name') or views[0].get('name') or 'Anytype view','pos':f'a{block_index:06d}'}])
                    modify_records(self.target,self.dest_sid,view_id,'views',records)
                    self.view_hosts[target_id]=view_id
                    markup=inline_markdown(self.dest_sid,target_id,table_key,
                        block.get('name') or views[0].get('name') or 'Anytype view',scope,layout=records[0]['layout'])
                    block.clear();block.update({'type':'any2any_inline_view','markdown':markup,
                        'failed':failed,'indent':original.get('indent',0)})
                else:
                    members=source_ids
                    table_key='default'
                    view_id,failed=create_saved_views(self.target,self.dest_sid,target_id,block,source_host,members,converter,issues,
                        root_id=self.view_hosts.get(target_id),table_key=table_key)
                    self.view_hosts[target_id]=view_id
                    block.clear();block.update({'type':'any2any_saved_view','name':original.get('name'),
                        'target_id':view_id,'failed':failed,'indent':original.get('indent',0)})
                report.update(status='partial' if failed else 'created',target_id=view_id,errors=failed)
            except (UnsupportedView,APIError,TypeError,ValueError,KeyError) as exc:
                issues.add('View not converted: '+str(exc))
                report['error']=str(exc)
                # The body notice is written after this attempt, never before:
                # it carries the reason so the page says why, not just that.
                block['unsupported_reason']=str(exc)
            self.view_reports.append(report)
        if self.journal and collection_owner and self.view_hosts.get(target_id):
            self.journal.put('collection-views',source_id,self.view_state(self.view_hosts[target_id]))
        if self.journal and source_id in self._saved_pages and self.view_hosts.get(target_id):
            self._saved_pages[source_id]['expected']['views']=self.view_state(self.view_hosts[target_id])
            self.journal.put('pages',source_id,self._saved_pages[source_id])
        doc['blocks']=blocks
        return doc

    def download_source_file(self, oid, fid, name):
        """Read a source payload, giving up fast on a file Anytype cannot serve.

        Anytype holds the connection open for a file whose bytes were never
        downloaded on this device. One such file costs the whole timeout, and
        a space full of them costs the whole run.
        """
        if self.files_degraded:
            raise FileUnavailable('File not available locally: transfers stopped for this import')
        try:
            return anytype_download(self.source, self.sid, fid)
        except FileUnavailable:
            self.unavailable_files.add(fid)
            self.report.setdefault('files_unavailable', []).append(
                {'source_id': fid, 'name': name, 'object_id': oid})
            if not self.files_degraded and len(self.unavailable_files) >= UNAVAILABLE_FILES_GIVE_UP:
                self.files_degraded = True
                self.general_warnings.add(
                    'File transfers stopped: Anytype no longer serves the content of the files '
                    '(open the source space in Anytype so that the files are downloaded locally)')
            raise

    def add_file(self, oid, fid, name, mime):
        # A source payload is shared across pages, while references stay space-local.
        key=(self.dest_sid,fid)
        if key in self.upload_cache:return self.upload_cache[key]
        if self.journal:
            saved=self.journal.get('files',fid)
            if saved:
                try:
                    get_file_info(self.target,self.dest_sid,saved['target_id'])
                    uri=ImportedFile(f'any://f/{self.dest_sid}/{saved["target_id"]}',saved['name'],
                                     saved['mime'],saved.get('width'),saved.get('height'))
                    self.upload_cache[key]=uri
                    return uri
                except APIError as exc:
                    if exc.status not in (404,410):raise
                    self.journal.forget('files',fid)
                    self.journal.forget('create:files',fid)
        original_name=safe_filename(name)
        inventory_name=safe_filename(self.names.get(fid,''))
        extra_mime=''
        if has_file_extension(inventory_name) and strip_import_prefix(inventory_name)==inventory_name:
            original_name=inventory_name
        else:
            if fid not in self.source_file_metadata_cache:
                try:
                    detail=self.source.object_detail(self.sid,fid)
                    self.source_file_metadata_cache[fid]=file_metadata(detail)
                    props=detail.get('properties') or {}
                    self.source_file_dimensions[fid]=(props.get('width_in_pixels'),props.get('height_in_pixels'))
                except (APIError,AttributeError,ValueError,TypeError):
                    self.source_file_metadata_cache[fid]=('','')
            source_name,extra_mime=self.source_file_metadata_cache[fid]
            if source_name:original_name=source_name
            elif inventory_name:original_name=inventory_name
        original_name=original_name or ('file-'+str(fid)[:14])
        content,detected=self.download_source_file(oid,fid,original_name)
        declared=mime if normalized_mime(mime) not in GENERIC_MIMES else extra_mime
        actual_mime=resolve_file_mime(original_name,declared,detected)
        if not has_file_extension(original_name):
            ext='.csv' if actual_mime=='text/csv' else mimetypes.guess_extension(actual_mime)
            if ext:original_name+=ext
            else:self.results[oid]['issues'].add('Source file extension not found: '+original_name)
        library=self.file_libraries.setdefault(self.dest_sid,FileLibrary(self.target,self.dest_sid))
        new=library.find(original_name,content)
        reused=new is not None
        if new is None:
            new=self.create_once('files', fid, lambda:attach_file(self.target,self.dest_sid,self.mapping[oid],original_name,content,actual_mime))
            library.register(original_name,content,new)
        width,height=self.source_file_dimensions.get(fid,(None,None))
        if self.journal:
            self.journal.put('files',fid,{'target_id':new,'name':original_name,'mime':actual_mime,'width':width,'height':height})
            self.journal.put('create:files',fid,{'state':'done','value':new})
        uri=ImportedFile(f'any://f/{self.dest_sid}/{new}',original_name,actual_mime,width,height)
        self.upload_cache[key]=uri
        self.report.setdefault('file_transfers',[]).append({'source_id':fid,'target_id':new,
            'name':original_name,'action':'reused' if reused else 'uploaded'})
        if actual_mime == 'text/csv':
            # Useful to diagnose a server-side regression without failing a
            # successful upload on older preview clients without this route.
            try:
                info = get_file_info(self.target, self.dest_sid, new)
                recorded = normalized_mime(info.get('mime') or info.get('mimeType'))
                if recorded and recorded != 'text/csv':
                    self.results[oid]['issues'].add(
                        f'CSV “{original_name}”: Anytwo stored type {recorded} instead of text/csv')
            except (APIError, ValueError, TypeError, KeyError, AttributeError):
                pass
        return uri

    def resolve_file_links(self, blocks):
        """Anytype may represent a file card as a link to its file object."""
        for block in blocks:
            if isinstance(block, list):
                self.resolve_file_links(block)
                continue
            if not isinstance(block, dict):
                continue
            if block.get('type') == 'link':
                fid = block.get('object_id') or block.get('objectId')
                if isinstance(fid, str) and fid:
                    if fid not in self.link_file_types:
                        document = self.source_views.docs.get(fid)
                        if document is None and fid not in self.names:
                            try:
                                document = self.source_views.document(fid)
                            except (APIError, ValueError):
                                pass
                        known = self.source_views.items.get(fid, {})
                        document = document or {}
                        kinds = [source.get(key) for source in (document, known, known.get('raw') or {})
                                 for key in ('kind', 'type', 'type_internal_key', 'layout')]
                        kinds = [re.sub(r'[^a-z]', '', value.casefold()) for value in kinds if isinstance(value, str)]
                        kind = next((value for value in kinds if value in FILE_TYPES | {'fileobject'}), None)
                        self.link_file_types[fid] = 'file' if kind == 'fileobject' else kind
                        if kind and document:
                            self.source_file_metadata_cache[fid] = file_metadata(document)
                            props = document.get('properties') or {}
                            if isinstance(props, dict):
                                self.source_file_dimensions[fid] = (props.get('width_in_pixels'), props.get('height_in_pixels'))
                    kind = self.link_file_types[fid]
                    if kind:
                        name, mime = self.source_file_metadata_cache.get(fid, ('', ''))
                        block.update(type=kind, object_id=fid, style='link',
                                     name=name or self.names.get(fid) or block.get('name'),
                                     mime_type=mime or block.get('mime_type'))
            for children in ('blocks', 'children', 'rows', 'cells'):
                if isinstance(block.get(children), list):
                    self.resolve_file_links(block[children])

    def copy_space_icon(self):
        """Copy source-space image metadata only after a new space ID is journaled."""
        image=self.plan['source_space'].get('icon_image')
        if not isinstance(image,str) or not image.strip():return
        from anytwo_backend import set_space_icon
        try:
            self.check();self.progress('Fetching the workspace image…')
            content,mime=anytype_download(self.source,self.sid,image.strip())
            mime=normalized_mime(mime)
            if not mime.startswith('image/'):raise APIError('The space icon is not an image.')
            name='workspace-icon'+(mimetypes.guess_extension(mime) or '.png')
            fid=set_space_icon(self.target,self.dest_sid,name,content,mime)
            saved=local_get(self.target.port,f'/v1/spaces/{_segment(self.dest_sid)}')
            if saved.get('iconCid')!=f'any://f/{self.dest_sid}/{fid}':
                raise APIError('The destination space icon could not be verified.')
            self.report['space_icon']={'status':'imported','file_id':fid}
        except APIError as exc:
            if exc.status==499:raise
            self.widget_warnings.add('Space image not carried over: '+str(exc))
            self.report['space_icon']={'status':'unavailable','error':str(exc)}

    def run(self):
        from anytwo_backend import server_version
        activate(self.language)
        self.destination_version = server_version(self.target)
        plan=self.plan; inv=self.inv
        if plan.get('mode') not in ('simple', None):
            raise APIError('Synchronization mode requires update management and is not enabled in this version. Choose “Simple import”.')
        roots, reasons, selected_cols = select_scope(inv,plan)
        entries, docs, read_errors = discover_documents(self.source,self.sid,inv,roots,reasons,bool(plan.get('follow_links')) and plan['selection']['kind']!='space',self.source_views, self.check, self.progress, keep_hidden=bool(plan.get('import_archived', True)))
        if not docs and entries: raise APIError('No readable source document. No write performed.')
        self.templates.discover(entries, docs, reasons, selected_cols)
        lifted=self.lift_titles(entries, docs)
        yield self.emit('message',message=f'Reading {len(docs)} source objects · {len(read_errors)} warning(s).')
        if lifted:
            yield self.emit('message',message=f'Titles lifted from the first block: {len(lifted)} object(s) without a name at the source.')
        try: metadata = anytype_property_definitions(self.source,self.sid)
        except APIError as exc:
            metadata={}; yield self.emit('message',message=f'! Property metadata unavailable: {exc} (cautious conversion)')
        # Inspect the type vocabulary before creating anything in Anytwo.
        # This is essential to keep empty (but user-defined) property columns.
        used_keys={str(obj.get('type') or '').casefold() for obj in entries.values()}
        for typ in inv['types']:
            key = str(typ['key'])
            if key.casefold() not in used_keys: continue
            try:
                detail = self.source.type_detail(self.sid,key) if hasattr(self.source,'type_detail') else {}
                if not isinstance(detail,dict): detail = {}
                label=(detail.get('properties') or {}).get('name')
                if label:
                    self.type_names[key]=label
                    self.type_names[str(typ.get('id'))]=label
                # L'emoji d'un type source ne peut pas devenir l'icône d'un
                # type de destination (elle n'accepte qu'un glyphe) : il part
                # dans le rapport, pour que rien ne disparaisse en silence.
                source_icon=(detail.get('properties') or {}).get('icon')
                if isinstance(source_icon,dict):
                    source_icon=source_icon.get('emoji') if source_icon.get('format')=='emoji' else ''
                if isinstance(source_icon,str) and source_icon:
                    self.type_emojis[key]=source_icon
                if detail.get('layout'):
                    self.type_layouts[key]=str(detail['layout'])
                defs = declared_properties(detail,metadata)
                for spec in defs:
                    if spec.get('format') == 'date':
                        spec['_requires_datetime'] = any(
                            date_has_time(source_value(doc, spec['key'])) or date_has_time(source_value(doc, spec['name']))
                            for oid, doc in docs.items() if (entries.get(oid) or {}).get('type') == key)
                if not defs and detail.get('property_definitions') is None:
                    yield self.emit('message', message=f'! Incomplete schema for type “{typ["name"]}”: columns without a value may be missing.')
            except APIError as exc:
                defs=[]
                yield self.emit('message', message=f'! Schema of type “{typ["name"]}” inaccessible: {exc}')
            self.type_defs[key]=defs
        archives=chat_histories(self.source,self.sid) if plan.get('archive_chats') else []
        if archives:yield self.emit('message',message=f'{len(archives)} chat(s) to import as archives.')
        target=plan['target']
        self._metadata_hash = fingerprint(metadata)
        created_space=[]
        def create_destination():
            sid=create_space(self.target,target['space_name'])
            created_space.append(sid)
            return sid
        self.dest_sid = self.resume_destination(target, create_destination)
        if self.dest_sid in created_space:self.copy_space_icon()
        # The Tasks, Bookmarks and Contacts mini apps are set up before the
        # first type or object: the screen offered their collections (Projects,
        # People, Organisations, Contacts) for this space, created or not.
        self.app_collections={}
        if plan.get('setup_apps', True):
            try:
                installed, app_notes = ensure_apps(self.target, self.dest_sid)
            except (APIError, OSError, ValueError) as exc:
                installed, app_notes = [], ['Mini apps not set up: '+str(exc)]
            if installed:
                yield self.emit('message',message='Mini apps set up in the destination: '+', '.join(installed)+'.')
            for note in app_notes:
                self.type_warnings.add(note)
                yield self.emit('message',message='! '+note)
            # Shown, not only installed: the apps in the sidebar and their
            # collections (Areas, Projects, People, Organisations, Contacts)
            # visible, so nothing has to be switched on by hand.
            try:
                shown, show_notes = show_apps(self.target, self.dest_sid)
            except (APIError, OSError, ValueError) as exc:
                shown, show_notes = [], ['Mini apps not shown in the sidebar: '+str(exc)]
            if shown:
                yield self.emit('message',message='Shown in the destination: '+', '.join(shown)+'.')
            for note in show_notes:
                self.type_warnings.add(note)
                yield self.emit('message',message='! '+note)
        try: self.app_collections=app_collection_ids(self.target,self.dest_sid)
        except (APIError, OSError, ValueError): self.app_collections={}
        dressed=self.dress_app_collections()
        if dressed:
            yield self.emit('message',message='Icon given to the collections of the mini apps: '+', '.join(dressed)+'.')
        # Le miroir de types est interrogé avant la première création : chaque
        # objet doit naître avec son type, pas en page filiée à une collection.
        self.types=TypeMirror(self.target,self.dest_sid,create_once=self.create_once,
                              warn=self.type_warnings.add,enabled=plan.get('mirror_types',True),
                              decisions=decisions_from(target.get('type_mappings')))
        mirror_state=self.mirror_state()
        if mirror_state=='absent':
            yield self.emit('message',message='! Types not reproduced in Anytwo: '
                            +(self.type_mirror_detail or 'type routes unavailable')
                            +' — objects are born as pages, as before.')
        elif mirror_state=='off':
            yield self.emit('message',message='Type mirror disabled: objects are born as pages.')
        self.add_pending_repairs(entries, docs, reasons)
        if target['space_mode']=='create':
            self.report['created']['space']={'id':self.dest_sid,'name':target['space_name']}
        yield self.emit('message',message=f'Espace Anytwo : {target["space_name"]} ({"existant" if target["space_mode"]=="existing" else "created"}).')
        for col in selected_cols:
            col_issues=set()
            try:
                source_col=self.source_views.document(col['id'])
                self.collection_documents[col['id']]=source_col
                if source_col.get('filters') or source_col.get('sorts'):
                    col_issues.add('Filters / sorts outside the view definition kept in the report')
                    self.view_reports.append({'source_id':col['id'],'source':source_col,'status':'unsupported','error':'Filters outside a structured view'})
            except (APIError,TypeError,ValueError,KeyError):
                col_issues.add('Advanced source collection configuration cannot be verified')
            self.collection_reports.append({'source_id':col['id'], 'name':col['name'], 'issues':sorted(col_issues)})
            cid = self.col('collection:'+col['id'],
                           target.get('collection_name') or col['name'] if len(selected_cols)==1 else col['name'],
                           target.get('collection_id') if len(selected_cols)==1 and target.get('collection_mode')=='existing' else None)
            yield self.emit('message',message=f'Collection “{col["name"]}” → {cid}')
        self.register_source_collections(docs)
        types_by_obj={obj['id']:typ for typ in inv['types'] for obj in typ['items']}
        member_cols={oid:[] for oid in docs}
        for source_id, source_doc in self.collection_documents.items():
            cid=self.col_cache.get('collection:'+source_id)
            source_ids=set(source_doc.get('collection_items',[]))
            source_ids.update(item['id'] for item in inv['members'].get(source_id,[]))
            for member_id in source_ids:
                if member_id in member_cols:member_cols[member_id].append(cid)
        # First pass: all pages and their collection memberships (no relations yet).
        # Les templates naissent AVANT les objets : le type a déjà son modèle
        # (source ou vierge) et son défaut quand le premier objet est créé.
        templates_ready=False
        for oid, obj in sorted(entries.items(), key=lambda item:item[0] not in self.templates.rows):
            if not templates_ready and oid not in self.templates.rows:
                templates_ready=True
                early=self.templates.mint_early(entries, docs)
                if early:
                    yield self.emit('message',message=f'Blank templates created before the import for {len(early)} type(s) without a source template.')
                self.templates.type_defaults_early()
            self.results[oid]={'name':obj['name'],'source_id':oid,'target_id':None,
                               'reason':reasons.get(oid,['Linked indirectly to the selection']),
                               'issues':set(), 'errors':[], 'status':'pending'}
            for eoid,msg in read_errors:
                if eoid==oid: self.warn(oid,msg)
            if oid not in docs:
                self.results[oid]['status']='error'
                self.results[oid]['errors'].append('Source object not readable')
                continue
            if oid in self.collection_documents:
                self.results[oid]['target_id']=self.col_cache['collection:'+oid]
                self.results[oid]['status']='created'
                continue
            props = {} if is_bookmark(obj,docs[oid]) else custom_properties(docs[oid],metadata)
            template = oid in self.templates.rows
            typ = None if template else types_by_obj.get(oid)
            typkey=(typ or {}).get('key') or obj.get('type') or 'page'
            cols=self.templates.scopes(oid, entries) if template else list(member_cols.get(oid,[]))
            # Existing source collection memberships own the properties. A type
            # collection is only a fallback for objects outside source collections.
            bookmark=is_bookmark(obj,docs[oid])
            # Le type miroir est demandé avant de choisir le propriétaire des
            # colonnes : un type qui porte ses propres colonnes rend la
            # collection jumelle inutile, et elle n'est plus créée.
            type_xkey=self.mirror_type(typkey,(typ or {}).get('name') or self.type_names.get(typkey) or typkey,
                                       bookmark=bookmark)
            type_owner=None if bookmark else self.type_owner(typkey)
            if template and self.mirror_row(typkey).get('name'):
                # Le bouton de création montre le nom du template : il porte
                # donc celui du type tel qu'il naît ici, renommé ou adopté.
                # Sans type miroir, il n'y a pas de nom à reprendre.
                label=self.template_label(typkey, obj.get('name'))
                if label and label != obj.get('name'):
                    obj=dict(obj); obj['name']=label
                    entries[oid]=obj; self.names[oid]=label
                    self.results[oid]['name']=label
            type_col=None
            if type_owner or bookmark:
                pass
            elif props or self.type_defs.get(typkey):
                # Les colonnes appartiennent à ce que l'objet EST. Une
                # collection de la source réunit des objets de plusieurs
                # types : une colonne créée là s'affiche sur tous ses membres,
                # et c'est ainsi que « Responsables » apparaissait sur des
                # notes. Sans type porteur (type adopté, type refusé, page),
                # le propriétaire est la collection du type, pas celle où
                # l'objet est rangé.
                type_col=self.type_column(typkey,(typ or {}).get('name') or typkey,force=True)
                if type_col and type_col not in cols: cols.append(type_col)
            # La collection demandée sur la ligne du type naît quoi qu'il
            # arrive : le type porte ses colonnes, sa collection porte ses
            # membres, et l'écran a coché les deux.
            if self.wants_type_collection(typkey):
                twin=self.type_column(typkey,(typ or {}).get('name') or typkey,force=True)
                if twin and twin not in cols: cols.append(twin)
            self.property_owner[oid]=type_owner or type_col or (cols[0] if cols else None)
            if target.get('collection_mode') in ('create','existing') and plan['selection']['kind']=='objects' and not cols:
                cols.append(self.col('selected-objects',target['collection_name'],
                                     target.get('collection_id') if target['collection_mode']=='existing' else None))
            cols=[x for x in cols if x]
            member_cols[oid]=cols
            if bookmark and not template:
                # The Bookmarks mini app chosen on the type row, or the native
                # bookmark option: the object IS a bookmark, its URL a value.
                row=self.mirror_row(typkey)
                to_app=str(row.get('xkey') or '').casefold()=='bookmark' or \
                    str(self.type_mapping(typkey).get('type_id') or '').casefold()=='bookmark'
                native=self.bookmark_type(force=to_app) if (to_app or not self.type_mapping(typkey).get('type_mode')) else None
                if native:
                    type_xkey=native
                    self.native_bookmarks.add(oid)
            try:
                icon = docs[oid].get('icon') or {}
                emoji = str(icon.get('emoji') or '') if isinstance(icon,dict) and icon.get('format')=='emoji' else (icon if isinstance(icon,str) else '')
                icon_warnings=[]
                reused = oid in self.mapping
                if reused:
                    pass
                elif template:
                    from anytwo_backend import create_template
                    self.mapping[oid]=self.create_once('objects', oid, lambda:create_template(self.target,self.dest_sid,obj['name'],cols,emoji=emoji or None,type_key=type_xkey,issues=icon_warnings,icon=self.type_icon(typkey)),
                                                       request=self.page_creation_request(obj['name'],cols,emoji,template=True,type_key=type_xkey))
                    self.results[oid]['issues'].update(icon_warnings)
                elif emoji:
                    self.mapping[oid]=self.create_once('objects', oid, lambda:create_object(self.target,self.dest_sid,obj['name'],cols,
                                                    emoji=emoji,icon_warnings=icon_warnings,type_key=type_xkey),
                                                       request=self.page_creation_request(obj['name'],cols,emoji,type_key=type_xkey))
                    self.results[oid]['issues'].update(icon_warnings)
                else:
                    self.mapping[oid]=self.create_once('objects', oid, lambda:create_object(self.target,self.dest_sid,obj['name'],cols,
                                                    icon_warnings=icon_warnings,type_key=type_xkey),
                                                       request=self.page_creation_request(obj['name'],cols,type_key=type_xkey))
                    self.results[oid]['issues'].update(icon_warnings)
                self.memberships[oid]=set(cols)
                self.results[oid]['target_id']=self.mapping[oid]
                self.results[oid]['status']='created'
                self.prepare_page(oid)
                if reused:
                    for cid in cols:
                        add_membership(self.target,self.dest_sid,self.mapping[oid],cid)
                if obj.get('state'):
                    # Archived at the source lands in the destination bin, one
                    # click from restore, instead of being dropped on read.
                    try:
                        add_membership(self.target,self.dest_sid,self.mapping[oid],BIN_COLLECTION)
                        self.results[oid]['issues'].add(BIN_NOTICE[obj['state']])
                    except APIError as exc:
                        self.warn(oid,f'Archived object not filed into the bin: {exc}')
                if oid in self._skip:
                    yield self.emit('message',message=f'Reused: {obj["name"]}')
                    continue
                icon_file=icon_file_id(icon)
                if icon_file:
                    try:
                        icon_uri=self.add_file(oid,str(icon_file),'icone-'+obj['name'],None)
                        self.write_property(self.target,self.dest_sid,self.mapping[oid],'any','icon',str(icon_uri))
                    except APIError as exc:self.warn(oid,'Image icon not uploaded: '+str(exc))
                elif isinstance(icon,dict) and icon.get('format') in ('image','file'):
                    self.warn(oid,'Image icon has no file identifier')
                elif icon and not emoji:
                    self.warn(oid,'Source icon format cannot be mapped automatically')
                yield self.emit('message',message=f'Created: {obj["name"]}')
            except APIError as exc:
                self.results[oid]['status']='error';self.results[oid]['errors'].append(str(exc))
                yield self.emit('message',message=f'! Cannot create “{obj["name"]}”: {exc}')
        if self.types is not None and self.types.rows:
            self.report['created']['types']=self.types.report_rows()
            created=[row for row in self.report['created']['types'] if row['created']]
            yield self.emit('message',message=f'Anytwo types: {len(created)} created, '
                            f'{len(self.report["created"]["types"])-len(created)} reused.')
        elif self.type_mirror_detail:
            self.report.setdefault('types',{})['unavailable']=self.type_mirror_detail
        from property_matching import review
        review(self,entries,docs,member_cols,metadata)
        for source_id,source_doc in self.collection_documents.items():
            cid=self.col_cache.get('collection:'+source_id)
            icon=source_doc.get('icon') or {}
            emoji=icon.get('emoji') if isinstance(icon,dict) and icon.get('format')=='emoji' else icon if isinstance(icon,str) else None
            if cid and plan.get('files') and icon_file_id(icon):
                fid=icon_file_id(icon)
                if fid:
                    temporary=source_id not in self.results
                    self.results.setdefault(source_id,{'issues':set()})
                    try:emoji=str(self.add_file(source_id,str(fid),'icone-collection.png',None))
                    except APIError as exc:self.results[source_id]['issues'].add('Collection icon not reproduced: '+str(exc))
                    finally:
                        if temporary:self.widget_warnings.update(self.results.pop(source_id)['issues'])
            if cid and emoji:
                try:self.write_property(self.target,self.dest_sid,cid,'any','icon',emoji)
                except APIError as exc:self.widget_warnings.add('Collection icon not reproduced: '+str(exc))
        # Define all source type columns, including empty ones, before writing values.
        for typkey,defs in self.type_defs.items():
            defined_owners=set()
            for oid,obj in entries.items():
                if (obj.get('type') or 'page') != typkey or oid not in self.mapping or is_bookmark(obj,docs.get(oid)): continue
                cid=self.property_owner.get(oid)
                if not cid or not defs or cid in defined_owners: continue
                defined_owners.add(cid)
                issues=self.results[oid]['issues']
                for spec in defs:
                    if spec['format'] == 'files':
                        continue
                    try:
                        pid,form=self.property(cid,spec['name'],spec['format'],None,issues,metadata,
                                      override=(declared_column_shape(spec)[0], enrich_descriptor(spec, declared_column_shape(spec)[1], issues)),
                                      source_key=str(spec.get('internal_key') or spec.get('key') or spec.get('id') or '') or None)
                        for alias in (spec['key'],spec['name'],spec.get('id'),spec.get('internal_key')):
                            if alias:
                                binding=(cid+'.'+pid,spec,form)
                                bucket=self.property_bindings.setdefault(str(alias).casefold(),[])
                                if not any(b[0]==binding[0] for b in bucket):bucket.append(binding)
                    except (APIError,ValueError,TypeError,KeyError) as exc:
                        self.results[oid]['errors'].append('Property definition “'+spec['name']+'”: '+str(exc))
                # Define empty fields once for each actual property owner.
        # Second pass: properties, links, files and content. Content failures must not be hidden.
        for oid,doc in docs.items():
            r = self.results.get(oid)
            if not r or not r['target_id']: continue
            if oid in self._skip:
                continue
            if oid in self.collection_documents:
                continue
            if not self.guard_page(oid):continue
            props={} if is_bookmark(entries[oid],doc) else custom_properties(doc,metadata)
            for dropped in identifier_properties(doc,metadata):
                # Nothing disappears in silence: the key is named in the report.
                r['issues'].add('Property without a name in the source skipped: '+dropped[:48])
            cols=member_cols.get(oid,[])
            for name,value in props.items():
                fmt=source_format(name,value,metadata)
                aliases=doc.get('property_internal_keys') or {}
                meta=metadata.get(str(aliases.get(name) or name).casefold(),metadata.get(name.casefold(),{}))
                typkey=entries[oid].get('type') or 'page'
                declared=next((s for s in self.type_defs.get(typkey,[]) if name.casefold() in (s['key'].casefold(),s['name'].casefold())),{})
                meta={**meta, **declared}
                fmt=str(meta.get('format') or fmt).casefold()
                label=str(meta.get('name') or name)
                if fmt in ('select','multi_select'):
                    # The detailed read answers a tag with the id of its option,
                    # never its name, and the options route of the source names
                    # options without ever giving their ids. Resolve the id
                    # against the source before it mints a tag called
                    # `bafyrei…` that the object never showed.
                    value=self.option_values(value,label,r['issues'])
                    if value in (None,[],''):
                        continue
                if fmt == 'files':
                    values=value if isinstance(value,list) else [value]
                    preview=[]
                    for fid in values:
                        if not isinstance(fid,str):
                            r['errors'].append(f'File property “{name}”: invalid id')
                            continue
                        if not plan.get('files'):
                            r['issues'].add('Property files not included (option disabled)')
                            continue
                        try:
                            uri=self.add_file(oid,fid,label+'-'+fid[:10],None)
                            preview.append(image_markdown(uri,getattr(uri,'name',label))
                                if getattr(uri,'mime','').startswith('image/') else file_html(uri,getattr(uri,'name',label)))
                        except APIError as exc:
                            r['errors'].append(f'Property file “{name}”: {exc}')
                    if preview:
                        self.property_previews.setdefault(oid,[]).append('**'+label+'**\n\n'+'\n\n'.join(preview))
                        r['issues'].add('File property “'+label+'”: content placed at the top of the page')
                    continue
                if not cols and not self.property_owner.get(oid):
                    r['errors'].append(f'Property “{name}” without a destination collection')
                    continue
                # Anytwo rejects an empty value for these formats instead of
                # ignoring it; writing "" aborted the whole property of a page.
                if isinstance(value,str) and not value.strip() and fmt in ('url','email','phone','number','date'):
                    r['issues'].add(f'Empty value skipped for the property “{label}”')
                    continue
                if fmt=='url' and isinstance(value,str) and not urlparse(value.strip()).scheme:
                    # Keep a relative address as text rather than lose it to a
                    # format the destination cannot store.
                    r['issues'].add(f'Non-absolute value for “{label}” kept as text')
                    fmt='text'
                primary=self.property_owner.get(oid) or cols[0]
                try:
                    if fmt=='objects':
                        values=value if isinstance(value,list) else [value]
                        kept=[v for v in values if isinstance(v,str) and v in self.mapping]
                        if len(kept)!=len(values):
                            # Keeping the relation format avoids a duplicate
                            # text column named "X (Anytype)" in the collection.
                            r['issues'].add(f'External reference in property “{name}” ignored')
                        if not kept:
                            continue
                        converted=['any://'+self.mapping[v] for v in kept]
                        # An Anytype relation holds many values. A column minted
                        # from the first object that happened to carry one
                        # refused every later object with two.
                        spec=('array',{'type':'relation','config':{'multiple':True}})
                    if fmt!='objects':
                        kind, form, converted = column_shape(fmt,value,r['issues'])
                    else:
                        kind,form=spec
                    if meta.get('_options_unavailable'):
                        r['issues'].add('Vocabulary and colours of “'+label+'” unavailable in the source API')
                    self.report.setdefault('property_settings',{})[str(meta.get('internal_key') or meta.get('key') or name)]=deepcopy(meta)
                    if fmt in ('select','multi_select') and meta.get('options') is not None:
                        form=declared_column_shape({**meta,'format':fmt})[1]
                    form=enrich_descriptor({**meta,'format':fmt,'name':label}, form, r['issues'])
                    if fmt=='date' and form.get('type')=='date' and date_has_time(converted):
                        form['type']='datetime'
                    pid,actual_form=self.property(primary,label,fmt,value,r['issues'],metadata,
                                                  override=(kind,form),
                                                  source_key=str(meta.get('internal_key') or meta.get('key') or '') or None)
                    if fmt in ('select','multi_select'):
                        # Options must be extended in a later pass if the column pre-exists.
                        options=actual_form.setdefault('options',{}) if isinstance(actual_form,dict) else {}
                        label_to_key={str(v.get('name')):k for k,v in options.items() if isinstance(v,dict)}
                        vs=value if isinstance(value,list) else [value]
                        for v in vs:
                            if v not in label_to_key:
                                new_key=slug(v,v)
                                # The owner of a column is a type as often as a
                                # collection: sending every option to the
                                # collections route lost the vocabulary of each
                                # type column (« collection not found »).
                                owner_kind,owner_handle=owner_path(primary)
                                target_write(self.target, f'/spaces/{_segment(self.dest_sid)}/{owner_kind}/{owner_handle}/properties/{_segment(pid)}',
                                             {'set': {f'xFormat.options.{new_key}.{k}':val for k,val in (form.get('options',{}).get(new_key) or {'name':v}).items()}},method='PATCH')
                                label_to_key[v]=new_key
                                options[new_key]=form.get('options',{}).get(new_key) or {'name':v}
                        converted=[label_to_key[v] for v in vs]
                    for alias in (name,label,meta.get('key'),meta.get('id'),meta.get('internal_key'),declared.get('key'),(doc.get('property_internal_keys') or {}).get(name)):
                        if alias:
                            binding=(primary+'.'+pid, {**meta,'format':fmt}, actual_form)
                            bucket=self.property_bindings.setdefault(str(alias).casefold(),[])
                            if not any(b[0]==binding[0] for b in bucket): bucket.append(binding)
                    try:
                        self.write_property(self.target,self.dest_sid,r['target_id'],primary,pid,converted)
                    except APIError as exc:
                        if fmt!='objects' or 'multiple' not in str(exc).casefold():
                            raise
                        # The source declares a single value for this relation
                        # and stores several. The values win, the declared
                        # limit is reported.
                        self.relax_single_relation(primary,pid)
                        self.write_property(self.target,self.dest_sid,r['target_id'],primary,pid,converted)
                        r['issues'].add(f'Single-value limit of “{label}” not reproduced: the object holds several')
                    self.written_properties.setdefault(oid,{})[primary+'.'+pid]={
                        'kind':kind,'format':fmt,'label':label,'spec':{**meta,'format':fmt},
                        'form':deepcopy(actual_form),'value':deepcopy(converted)}
                except (APIError,KeyError,ValueError,TypeError) as exc:
                    r['errors'].append(f'Property “{name}”: {exc}')
        self.templates.attach_scopes(entries)
        self.templates.mirror_values()
        minted = self.templates.mint_missing(entries, docs)
        if minted:
            yield self.emit('message', message=f'Blank templates created for {len(minted)} type(s) without a source template.')
        self.templates.seed_blank_properties()
        # Third pass: views and page bodies use the complete property/id mapping.
        converter=ViewConverter(self.property_bindings,self.mapping,
            {k[5:]:v for k,v in self.col_cache.items() if k.startswith('type:')},metadata,anytype_controls=True)
        for source_id,source_doc in self.collection_documents.items():
            cid=self.col_cache.get('collection:'+source_id)
            issues=set()
            scoped=converter
            for block in source_doc.get('blocks',[]):
                if block.get('type')!='dataview':continue
                try:
                    _,scoped=self.inline_scope(source_id,block,
                        source_doc.get('collection_items',[o['id'] for o in inv['members'].get(source_id,[])]),converter,issues)
                except (UnsupportedView,APIError,ValueError,TypeError,KeyError) as exc:
                    issues.add('Collection properties not reproduced: '+str(exc))
            self.convert_views(source_doc,cid,scoped,issues,source_id)
            if source_id in self.results:
                self.results[source_id]['issues'].update(issues)
            report=next((r for r in self.collection_reports if r.get('source_id') == source_id),None)
            if report is not None: report['issues']=sorted(set(report['issues'])|issues)
        for oid,doc in docs.items():
            r=self.results[oid]
            if not r['target_id']: continue
            if oid in self._skip:
                yield self.emit('object',**{**r,'issues':sorted(r['issues'])})
                continue
            if oid in self.collection_documents:
                r['status']='partial' if r['issues'] or r['errors'] else 'imported'
                yield self.emit('object',name=r['name'],source_id=oid,target_id=r['target_id'],
                    status=r['status'],reason=r['reason'],issues=sorted(r['issues']),errors=r['errors'])
                continue
            if not self.guard_page(oid):
                yield self.emit('object',**{**r,'issues':sorted(r['issues'])})
                continue
            props=custom_properties(doc,metadata)
            doc=self.convert_views(doc,r['target_id'],converter,r['issues'],oid)
            self.resolve_file_links(doc.get('blocks') or [])
            issues=r['issues']
            self.convert_property_blocks(doc,oid,issues)
            if plan.get('clean_template_hints', True):
                doc['blocks']=clean_template_hints(doc.get('blocks') or [],issues)
            if self.destination_version >= (0, 4, 1):
                from native_blocks import native_toc
                doc['blocks']=promote_nested_tocs(doc.get('blocks') or [],issues)
                for index, block in enumerate(doc.get('blocks') or []):
                    if isinstance(block, dict) and block.get('type') in ('table_of_contents','tableOfContents'):
                        block.update(type='any2any_toc', markdown=native_toc(oid,str(block.get('id') or index)))
            cover=doc.get('cover')
            cover_line=''
            if isinstance(cover,dict) and cover.get('format') in ('image','file') and cover.get('file'):
                if plan.get('files'):
                    try:
                        uri=self.add_file(oid,str(cover['file']),'couverture-'+r['name']+'.png','image/png')
                        cover_line=image_markdown(uri,page_text('label.cover',name=r['name']))
                        issues.add('Cover added inside the page (original presentation not reproduced)')
                    except APIError as e:
                        issues.add('Cover image not imported: '+str(e))
                else:
                    issues.add('Cover image not imported (files option disabled)')
            elif cover:
                issues.add('Anytype cover not reproduced')
            query_missing = ('query_source' in doc or bool(doc.get('views'))) and not any(
                b.get('type') in ('dataview', 'any2any_inline_view', 'any2any_saved_view')
                for b in doc.get('blocks', []) if isinstance(b, dict)
            )
            if query_missing:
                issues.add('Dynamic views / queries not reproduced')
                self.view_reports.append({'source_id':oid,'status':'unsupported','source':deepcopy(doc),'error':'Definition has no usable view block'})
            if props and (doc.get('property_settings') or doc.get('property_definitions')):
                issues.add('Anytype property scope not reproduced (values moved to columns)')
            for warning in (doc.get('warnings') or []):
                detail = warning.get('message') or warning.get('code') if isinstance(warning, dict) else str(warning)
                issues.add('Anytype read: '+str(detail)[:160])
            def load_file(fid, name, mime): return self.add_file(oid,fid,name,mime)
            markdown_embeds=[]
            if not is_bookmark(entries[oid],doc):
                doc=hydrate_bookmark_blocks(doc,self.source,self.sid,self.names)
            if is_bookmark(entries[oid],doc):
                url=bookmark_url(doc) or url_in_text(r['name'])
                markdown=''
                if url and oid in self.native_bookmarks:
                    # A native bookmark draws its own card: the URL is a value
                    # of the object, not a line of text in its body.
                    owner,prop=self.bookmark_url_property()
                    try:
                        if not prop:
                            raise APIError('URL column of the bookmark type not resolved')
                        self.write_property(self.target,self.dest_sid,r['target_id'],owner,prop,url)
                    except APIError as exc:
                        issues.add('Bookmark URL not written: '+str(exc))
                        markdown=titled_link(r['name'],url)
                else:
                    markdown=titled_link(r['name'],url) if url else notice('notice.bookmark_not_imported')
                    issues.add('Bookmark converted to a titled link' if url else 'Bookmark without a usable URL')
            else:
                markdown_embeds=[]
                markdown = render_blocks(doc,self.mapping,self.dest_sid,self.names,bool(plan.get('files')),
                                         load_file,issues,native_embeds=markdown_embeds,
                                         keep_underline=self.destination_version >= (0, 4, 1))
            # Source file objects may have no editor blocks at all. Keep their
            # actual payload as a downloadable attachment on the target page.
            source_type=(next((x for x in entries.values() if x['id']==oid),{}) .get('type') or '').casefold()
            if source_type in FILE_TYPES and not any(b.get('type') in FILE_TYPES for b in doc.get('blocks') or [] if isinstance(b,dict)):
                if plan.get('files'):
                    try:
                        uri=self.add_file(oid,oid,r['name'],None)
                        markdown += '\n\n'+(image_markdown(uri,getattr(uri,'name',r['name'])) if source_type=='image' else file_html(uri,getattr(uri,'name',r['name'])))
                    except APIError as e:
                        issues.add('Source file not imported: '+str(e))
                        markdown+='\n\n'+notice('notice.source_file')
                else:
                    issues.add('Source file not imported (option disabled)')
            # Icons are object metadata, not body text. An optional native emoji
            # value is attempted at object creation; never duplicate it here.
            if cover_line:
                markdown='\n\n'.join(x for x in (cover_line,markdown) if x)
            if self.property_previews.get(oid):
                markdown='\n\n'.join([*self.property_previews[oid],markdown])
            if query_missing:
                markdown += '\n\n'+notice('notice.dynamic_views')
            description=(doc.get('properties') or {}).get('description') if isinstance(doc.get('properties'),dict) else None
            if description:
                description=replace_inline_links(str(description),self.mapping,self.dest_sid,self.names,issues)
                markdown='> '+description+'\n\n'+markdown
            if {'Link to an object that was not imported','Mention of an object that was not imported'} & issues:
                markdown+='\n\n'+notice('notice.missing_links')
            # Property failures are also explicit in the target page.
            if r['errors']:
                markdown += '\n\n'+notice('notice.partial_properties')
            if markdown.strip():
                if not self.guard_page(oid):
                    yield self.emit('object',**{**r,'issues':sorted(r['issues'])})
                    continue
                try:
                    write_markdown_with_embeds(self.target,self.dest_sid,r['target_id'],markdown,markdown_embeds,issues,writer=self.write_body)
                except APIError as e:
                    # Retry a conservative representation rather than replacing
                    # the entire page by one warning and losing all its text.
                    if not is_bookmark(entries[oid],doc):
                        simpler_issues=set()
                        fallback=render_blocks(doc,self.mapping,self.dest_sid,self.names,
                                               bool(plan.get('files')),load_file,simpler_issues,
                                               rich_mode=False)
                        fallback=notice('notice.rich_rejected')+'\n\n'+fallback
                    else:
                        fallback=markdown
                    if cover_line:
                        fallback='\n\n'.join(x for x in (cover_line,fallback) if x)
                    if self.property_previews.get(oid):
                        fallback='\n\n'.join([*self.property_previews[oid],fallback])
                    try:
                        self.write_body(self.target,self.dest_sid,r['target_id'],fallback)
                        r['issues'].add('Rich rendering rejected by Anytwo: simplified version imported')
                    except APIError as e2:
                        r['errors'].append(f'Content: {e}; fallback attempt: {e2}')
                        try:
                            self.write_body(self.target,self.dest_sid,r['target_id'],notice('notice.content_failed'))
                        except APIError:
                            r['errors'].append('Cannot insert the replacement message into the page.')
            r['status'] = 'partial' if r['errors'] or r['issues'] else 'imported'
            self.checkpoint_page(oid)
            output={'name':r['name'],'source_id':oid,'target_id':r['target_id'],
                    'status':r['status'],'reason':r['reason'],
                    'issues':sorted(issues),'errors':r['errors']}
            yield self.emit('object', **output)
        # Include objects that were unreadable or impossible to create.
        for oid,r in self.results.items():
            if r['target_id'] and oid in docs: continue
            yield self.emit('object',name=r['name'],source_id=oid,target_id=r['target_id'],
                            status='error',reason=r['reason'],issues=sorted(r['issues']),errors=r['errors'])
        # Chats remain excluded from normal page/type discovery. Only this
        # explicit option creates archive pages; never call target chat APIs.
        if plan.get('import_chats'):
            from api_clients import paginated,item_id,item_name
            from urllib.parse import quote
            chats=paginated(self.source.port,f'/v2/spaces/{quote(self.sid,safe="")}/chats',self.source.key)
            for chat in chats:
                oid=item_id(chat)
                if not oid:continue
                name=item_name(chat)
                saved=self.journal.get('create:chats',oid,{}) if self.journal else {}
                reused=saved.get('state')=='done'
                if reused:
                    try:local_get(self.target.port,f'/v1/spaces/{_segment(self.dest_sid)}/objects/{_segment(saved["value"])}')
                    except APIError as exc:
                        if exc.status not in (404,410):raise
                        self.journal.forget('create:chats',oid);reused=False
                result={'name':name,'source_id':oid,'target_id':None,'reason':['Chat from the source space'],
                        'issues':set(),'errors':[],'status':'error','reused':reused}
                self.results[oid]=result;self._source_entries[oid]={'type':'chat'}
                try:
                    from native_chat import ensure_chat
                    cid=self.create_once('chats',oid,lambda:ensure_chat(self.target,self.dest_sid))
                    result['target_id']=cid;result['status']='partial'
                    result['issues'].add('Chat recreated without messages: source title and icon not retained')
                except APIError as exc:result['errors'].append(str(exc))
                yield self.emit('object',**{**result,'issues':sorted(result['issues'])})
        for history in archives:
            oid=history['id'];name='Chat archive · '+history['name']
            r={'name':name,'source_id':oid,'target_id':None,'reason':['Chat archive option of the source space'],
               'issues':set(history['warnings']),'errors':[],'status':'error'}
            self.results[oid]=r
            self._source_entries[oid]={'id':oid,'name':name,'type':'chat_archive'}
            self._source_docs[oid]=deepcopy(history)
            self.report.setdefault('chat_archives',[]).append(history)
            try:
                self.mapping[oid]=self.create_once('objects', oid, lambda:create_object(self.target,self.dest_sid,name,[]),
                                                       request=self.page_creation_request(name,[]))
                r['target_id']=self.mapping[oid]
                self.prepare_page(oid)
                if oid in self._skip:
                    yield self.emit('object',**{**r,'issues':sorted(r['issues'])})
                    continue
                content=chat_markdown(history,bool(plan.get('files')),
                    lambda fid,label,mime:self.add_file(oid,fid,label,mime),r['issues'],
                    lambda text:replace_inline_links(text,self.mapping,self.dest_sid,self.names,r['issues']),
                    lambda ref:titled_link(self.names.get(ref,page_text('label.linked_object')),reference_link(ref,self.mapping,self.dest_sid,self.names)) if ref in self.mapping else None)
                self.write_body(self.target,self.dest_sid,r['target_id'],content)
                r['status']='partial' if r['issues'] else 'imported'
                self.checkpoint_page(oid)
            except (APIError,ValueError,TypeError,KeyError) as exc:r['errors'].append(str(exc))
            yield self.emit('object',**{**r,'issues':sorted(r['issues'])})
        self.templates.defaults(entries, docs)
        for warning in sorted(self.templates.warnings):
            yield self.emit('message', message='! '+warning)
        removed = self.remove_import_artifacts(list(docs.values()), metadata)
        if removed:
            self.report['removed_properties'] = removed
            yield self.emit('message', message='Anytype bookkeeping properties removed: '
                            + ', '.join(sorted({item['name'] for item in removed})) + '.')
        widgets = self.import_widgets(entries, docs)
        if widgets:
            self.report['widgets'] = widgets
            count = sum(widget['status'] == 'created' for widget in widgets)
            yield self.emit('message', message=f'Anytwo Overview: {count} widget(s) added, {len(widgets)-count} already present.')
        orphans = self.import_orphan_files()
        if orphans:
            imported = sum(row['status'] == 'imported' for row in orphans)
            yield self.emit('message', message=f'Files without an object: {imported} imported, '
                            f'{len(orphans)-imported} unavailable.')
        elif self.report.get('orphan_files_pending') and not self.plan.get('orphan_files', True):
            yield self.emit('message', message='Files without an object left in the source (option disabled).')
        starring = self.plan.get('import_favorites', True)
        favorites = self.import_favorites(entries, write=starring)
        if favorites:
            self.report['favorites'] = favorites
            starred = sum(favorite['status'] == 'created' for favorite in favorites)
            yield self.emit('message', message=f'Anytwo favourites: {starred} added, {len(favorites)-starred} already present.')
        elif not starring and self.report.get('favorites_announced'):
            yield self.emit('message', message='Favourites of the source left aside (option disabled).')
        for warning in sorted(self.widget_warnings | self.general_warnings):
            yield self.emit('message', message='! '+warning)
        self.save_resume_state()
        self.finish_report()
        self.finish_source_reads()
        yield self.emit('summary',**self.report)
