"""Pure selection, indexing and simulation helpers. No write calls anywhere."""
from __future__ import annotations
import re
from urllib.parse import unquote
from collections import deque
from typing import Any
from api_clients import APIError


def is_collection(obj):
    # v2 layouts and older API shapes are deliberately both understood.
    raw = obj.get('raw') or {}
    type_ = str(obj.get('type') or '').lower()
    layout = str(obj.get('layout') or raw.get('layout') or '').lower()
    return type_ in ('collection', 'object_type_collection') or layout == 'collection' or raw.get('kind') == 'collection'


# Anytype exposes discussion/chat as objects in some client builds. These
# represent conversations, not importable pages, and must stay out of the UI,
# including collection membership and linked-object discovery.
NON_IMPORTABLE_TYPES = {'chat', 'chats', 'discussion', 'discussions',
                        'message', 'messages', 'space_chat', 'chat_message'}


def is_conversation(obj):
    raw = obj.get('raw') or obj
    values = (obj.get('type'), obj.get('layout'), raw.get('kind'),
              raw.get('layout'), raw.get('type'), raw.get('type_key'),
              raw.get('typeKey'))
    for value in values:
        if isinstance(value, dict):
            value = value.get('key') or value.get('name') or value.get('id')
        if str(value or '').casefold().strip().replace('-', '_') in NON_IMPORTABLE_TYPES:
            return True
    if raw.get('isChat') is True or raw.get('is_chat') is True or raw.get('isDiscussion') is True:
        return True
    return False


GENERIC_TYPES = {'page', 'pages', 'note', 'notes'}

# Anytype serialises inline @ mentions as HTML-like tags inside block text.
# Both object_id and objectId, and single or double quotes, are accepted.
INLINE_MENTION_RE = re.compile(
    r'<mention\b[^>]*?\bobject_?id\s*=\s*(?:"([^"]*)"|\'([^\']*)\')[^>]*>(.*?)</mention>',
    re.IGNORECASE | re.DOTALL)

# These are intrinsic Anytwo fields, not collection columns. Names, icons and
# type identifiers are intrinsic to object creation as well.
INTRINSIC_PROPERTIES = {
    'name', 'title', 'icon', 'type', 'id', 'createdate', 'creationdate',
    'created_date', 'createddate', 'created_time', 'created_at', 'createdat', 'creation_date', 'createdby',
    'created_by', 'creator', 'author', 'lastmodifieddate', 'last_modified_date',
    'last_modified_by', 'modifiedby', 'modified_by', 'modifiedat',
    'modified_at', 'lastmodifiedby', 'last_modified_time', 'updated_at',
    # Anytype internal metadata, never user-created data columns.
    'resolved_layout', 'resolvedlayout', 'origin', 'created_in_context',
    'created_in_context_ref', 'createdincontext', 'layout_align',
    'internal_key', 'is_archived', 'revision', 'last_opened_date',
    'space_id', 'workspace_id', 'sync_status', 'created_in_context_ref',
    'import_type', 'image_kind', 'participant_permissions', 'participant_status',
    'source_object', 'sourceobject',
}


def has_custom_fields(source, key='properties'):
    """True/False when fields are explicit; None when API omitted them.

    Missing fields are *not* proof that an object is property-free. This is
    deliberately conservative to avoid selecting 'without collection' by mistake.
    """
    if not isinstance(source, dict):
        return None
    fields = source.get(key)
    if fields is None:
        return None
    if not isinstance(fields, (dict, list)):
        return None
    if isinstance(fields, dict):
        identifiers = fields.keys()
    else:
        identifiers = [(f.get('property') or f.get('key') or f.get('name') or f.get('id') or '')
                       for f in fields if isinstance(f, dict)]
    for field in identifiers:
        normalized = str(field).casefold().replace('-', '_').replace(' ', '_')
        if normalized and normalized not in INTRINSIC_PROPERTIES:
            return True
    return False


def property_state(typ, items):
    """Classify a type as 'yes', 'no', or 'unknown' w.r.t. custom fields."""
    type_fields = has_custom_fields(typ, 'property_definitions')
    if type_fields is None:
        type_fields = has_custom_fields(typ, 'properties')
    object_fields = [has_custom_fields(x.get('raw', x)) for x in items]
    results = [type_fields, *object_fields]
    if True in results:
        return 'yes'
    if results and all(v is False for v in results):
        return 'no'
    return 'unknown'


def requires_collection(typ):
    # Without a confirmed negative, assume columns may exist.
    return typ.get('property_state', 'unknown') != 'no'



TYPE_DESTINATION_MODES = ('same', 'rename', 'existing', 'page')


def type_decisions(target):
    """La destination choisie pour chaque type de la source, par clé.

    L'écran envoie une ligne par type ; une ligne absente garde le
    comportement d'avant, le type recréé sous le nom de la source.
    """
    return {str(row.get('key')): row for row in (target.get('type_mappings') or [])
            if isinstance(row, dict) and row.get('key')}


def check_type_decision(row, label):
    """Le choix fait pour un type, vérifié avant la moindre écriture.

    Un nom manquant ou un type de destination disparu arrête l'essai à
    blanc, là où rien n'est encore créé.
    """
    mode = str(row.get('type_mode') or 'same').strip() or 'same'
    if mode not in TYPE_DESTINATION_MODES:
        raise APIError(f'Unknown type destination for “{label}”.')
    if mode == 'rename' and not str(row.get('type_name') or '').strip():
        raise APIError(f'Give a name to the new type of “{label}”.')
    if mode == 'existing' and not str(row.get('type_id') or '').strip():
        raise APIError(f'Choose the Anytwo type for “{label}”.')
    return mode


def type_decision_notes(inventory, target, keys):
    """Dit, type par type, ce que l'import va créer, réutiliser ou laisser.

    Anytype donne la même mise en page à des types différents : le choix est
    celui de l'utilisateur, et l'essai à blanc le répète avant d'écrire quoi
    que ce soit.
    """
    decisions = type_decisions(target)
    for typ in inventory['types']:
        if typ['key'] not in keys:
            continue
        row = decisions.get(typ['key'], {})
        mode = check_type_decision(row, typ['name'])
        if mode == 'same':
            # Anytype's own Page type lands on Anytwo's Page, the default
            # type of new pages, instead of becoming a second page type.
            from target_types import is_source_page
            if is_source_page(typ['key']):
                mode = 'page'
        count = len(typ['items'])
        label = typ['name']
        if mode == 'page':
            yield f'TYPE “{typ["name"]}” → Anytwo Page type: the objects are born as pages ({count} object(s)).'
            continue
        elif mode == 'existing':
            target_name = str(row.get('type_target_name') or row.get('type_id') or '')
            label = target_name
            yield f'TYPE “{typ["name"]}” → existing Anytwo type “{target_name}” ({count} object(s)); its columns stay unchanged.'
        else:
            name = str(row.get('type_name') or '').strip() if mode == 'rename' else ''
            label = name or typ['name']
            yield f'TYPE « {typ["name"]} » → type Anytwo « {label} », créé s’il n’existe pas, avec son template portant son nom ({count} objet(s)).'
        # La case cochée sur la ligne : la collection naît à côté du type et
        # porte le même nom, celui que le type prend dans Anytwo.
        if row.get('type_collection'):
            yield f'TYPE « {typ["name"]} » → collection « {label or typ["name"]} » créée à côté du type.'


def is_generic_type(typ):
    return str(typ.get('key', '')).casefold() in GENERIC_TYPES or str(typ.get('layout', '')).casefold() == 'note'


def build_inventory(api, space_id, progress=None, include_hidden=False):
    say = progress or (lambda x: None)
    say('Reading space objects and types…')
    # Hidden objects are read so the selection screen can count them honestly;
    # whether they are written is the plan's call, not the reader's.
    rows = api.objects(space_id, include_hidden=True) if include_hidden else api.objects(space_id)
    all_objects = [o for o in rows if not is_conversation(o)]
    types_list = [t for t in api.types(space_id) if not is_conversation(t)]
    # An archived collection stays out of the destination: it is a place, and a
    # place read from the bin would be reborn as a live one.
    collections = sorted((x for x in all_objects if is_collection(x) and not x.get('state')),
                         key=lambda x: x['name'].casefold())
    members = {}
    claimed = set()
    for i, col in enumerate(collections, 1):
        say(f'Analyse des collections ({i}/{len(collections)}) : {col["name"]}')
        items = [o for o in api.members(space_id, col['id']) if not is_conversation(o)]
        members[col['id']] = items
        claimed.update(item['id'] for item in items)
    # Membership in a collection is independent of an object's Type: never hide
    # a Book just because it also belongs to a user-created collection.
    objects = [x for x in all_objects if not is_collection(x)]
    known = {str(t['key']).casefold(): t for t in types_list}
    for item in objects:
        key = str(item.get('type', '')).strip()
        if not key:
            key = 'unknown'
        if key.casefold() not in known:
            known[key.casefold()] = {'id': key, 'key': key, 'name': key.title(), 'layout': item.get('layout', '')}
    groups = []
    for t in known.values():
        if is_conversation(t):
            continue
        key = str(t['key']).casefold()
        aliases = {key, str(t['id']).casefold()}
        items = sorted((x for x in objects if str(x.get('type', '')).casefold() in aliases),
                       key=lambda x: x['name'].casefold())
        if items:
            meta = t
            if is_generic_type(t) and has_custom_fields(t, 'property_definitions') is None:
                # A Page/Note might have custom columns even though the basic
                # type list is sparse. Probe the type once, not each object.
                fetch = getattr(api, 'type_detail', None)
                if fetch:
                    try:
                        detail = fetch(space_id, t['key'])
                        if isinstance(detail, dict):
                            meta = {**t, **detail}
                    except APIError:
                        pass
            state = property_state(meta, items)
            groups.append({'id': t['id'], 'key': t['key'], 'name': t['name'], 'layout': t.get('layout', ''),
                           'generic': is_generic_type(t), 'property_state': state,
                           'requires_collection': state != 'no', 'items': items})
    groups.sort(key=lambda t: (t['name'].casefold(), t['key']))
    standalone = sorted((x for x in objects if x['id'] not in claimed), key=lambda x: x['name'].casefold())
    return {'all': all_objects, 'collections': collections, 'members': members,
            'types': groups, 'objects': objects, 'standalone': standalone,
            'stats': {'total': len(all_objects), 'collections': len(collections),
                      'types': len(groups), 'standalone': len(standalone),
                      'archived': len([x for x in all_objects if x.get('state') == 'archived']),
                      'bin': len([x for x in all_objects if x.get('state') == 'bin'])}}


def summary_inventory(inventory):
    # Les identifiants des membres voyagent avec la collection : l'écran doit
    # savoir quels types une collection contient pour n'afficher que ceux-là.
    return {'collections': [{**{k: col[k] for k in ('id', 'name', 'type')},
                              'count': len(inventory['members'].get(col['id'], [])),
                              'item_ids': [obj['id'] for obj in inventory['members'].get(col['id'], [])]}
                             for col in inventory['collections']],
            'types': [{'id': t['id'], 'key': t['key'], 'name': t['name'],
                       'generic': t['generic'], 'property_state': t.get('property_state', 'unknown'),
                       'requires_collection': requires_collection(t), 'count': len(t['items']),
                       'items': [{k: obj[k] for k in ('id', 'name', 'type')} for obj in t['items']]}
                      for t in inventory['types']],
            'stats': inventory['stats']}


def identify_links(document, known_ids, self_id):
    """Conservative references (object IDs, not arbitrary words or external URLs)."""
    refs = set()
    names = {'target', 'target_id', 'targetId', 'object_id', 'objectId', 'ref',
             'object', 'linked_object', 'linkedObject', 'links', 'objects', 'references',
             'relation', 'relations', 'value', 'ids', 'id'}

    def visit(value, key='', depth=0):
        if depth > 26:
            return
        if isinstance(value, dict):
            for k, v in value.items():
                visit(v, k, depth+1)
        elif isinstance(value, list):
            for v in value:
                visit(v, key, depth+1)
        elif isinstance(value, str):
            if value in known_ids and value != self_id and (key in names or key.endswith('_id')):
                refs.add(value)
            if 'anytype://object?objectId=' in value:
                for match in re.finditer(r'anytype://object\?objectId=([^)&\s]+)', value):
                    oid = unquote(match.group(1))
                    if oid in known_ids and oid != self_id:
                        refs.add(oid)
            if '<mention' in value:
                for match in INLINE_MENTION_RE.finditer(value):
                    oid = unquote(match.group(1) or match.group(2) or '')
                    if oid in known_ids and oid != self_id:
                        refs.add(oid)
    visit(document)
    return refs


def fidelity_notes(plan):
    """Announce, in the dry run, what the fidelity options will do.

    All of them default to the engine behaviour: an import screen that
    predates them still cleans the template leftovers, mints the blank
    templates, mirrors the source types, imports the archive, stars what
    the source starred and brings down the files no object points at.
    """
    if plan.get('clean_template_hints', True):
        yield 'FIDELITY: Anytype template instruction lines and dead headings removed from the imported bodies.'
    else:
        yield 'FIDELITY: template leftovers kept as they are (option disabled).'
    if plan.get('blank_templates', True):
        yield 'FIDELITY: a blank template will be created for every imported type without a source template.'
    else:
        yield 'FIDELITY: no blank template created (option disabled).'
    if plan.get('mirror_types', True):
        yield 'FIDELITY: the source types will be recreated in Anytwo and every object will be born as its own.'
        yield ('FIDÉLITÉ : chaque type suit le choix fait à l’écran — type recréé sous son nom, '
               'type créé sous un autre nom, type Anytwo existant, ou aucun type.')
    else:
        yield 'FIDELITY: types not recreated; objects are born as pages (option disabled).'
    if plan.get('import_archived', True):
        yield 'FIDELITY: the archived objects and the bin of the source will be imported into the Anytwo bin (restorable in one click).'
    else:
        yield 'FIDELITY: archived objects and bin left aside (option disabled).'
    if plan.get('import_favorites', True):
        yield 'FIDELITY: the favourites of the source will be starred in Anytwo (account list, across every space).'
    else:
        yield 'FIDELITY: favourites of the source not carried over (option disabled).'
    if plan.get('native_bookmarks', True):
        yield ('FIDÉLITÉ : les bookmarks de la source deviendront des favoris natifs, '
               'avec leur URL et leur favicon, au lieu de pages portant un lien.')
    else:
        yield 'FIDELITY: bookmarks imported as pages with a titled link (option disabled).'
    if not plan.get('files'):
        pass
    elif plan.get('orphan_files', True):
        yield ('FIDÉLITÉ : les fichiers que la source ne rattache à aucun objet seront importés '
               'et rassemblés sur une page de l’espace cible.')
    else:
        yield 'FIDELITY: files without an object left in the source (option disabled).'


def simulate(anytype, inventory, plan):
    """Yield a safe read-only preview; the importer is not implemented yet."""
    selection = plan.get('selection') or {}
    kind = selection.get('kind')
    source_space = plan.get('source_space') or {}
    if kind not in ('space', 'collection', 'types', 'objects'):
        raise APIError('Select a space, a collection, one or more types or objects.')
    target = plan.get('target') or {}
    if not (target.get('space_name') or '').strip():
        raise APIError('Define a destination space.')
    if target.get('collection_mode') == 'create' and not (target.get('collection_name') or '').strip():
        raise APIError('Enter the new collection name.')
    selected = []
    additional_collections = []
    if kind == 'space':
        selected = inventory['objects']+inventory['collections']
        yield f'SPACE: {source_space.get("name", "?")} — {len(selected)} objects, {len(inventory["collections"])} collections and {len(inventory["types"])} types.'
        additional_collections = [x['name'] for x in inventory['collections']]
        additional_collections += [t['name'] for t in inventory['types'] if not t['generic'] or requires_collection(t)]
    elif kind == 'collection':
        cid = selection.get('collection_id')
        collection = next((x for x in inventory['collections'] if x['id'] == cid), None)
        if not collection:
            raise APIError('Collection source introuvable : rechargez la liste.')
        selected = inventory['members'].get(cid, [])
        yield f'Collection: {collection["name"]} — {len(selected)} item(s).'
    elif kind == 'types':
        keys = set(selection.get('type_keys') or [])
        matched = [t for t in inventory['types'] if t['key'] in keys]
        if not keys or len(keys) != len(matched):
            raise APIError('Selected types not found: reload the space.')
        mappings = {x.get('key'): x for x in (target.get('type_mappings') or [])}
        ids = set()
        for t in matched:
            setting = mappings.get(t['key'])
            if not setting:
                raise APIError(f'Missing mapping for type “{t["name"]}”.')
            coll_mode = setting.get('collection_mode')
            if coll_mode not in ('none', 'existing', 'create'):
                raise APIError(f'Incorrect destination for type “{t["name"]}”.')
            if coll_mode == 'none' and requires_collection(t):
                raise APIError(f'Type “{t["name"]}” must be imported into a collection to keep its properties.')
            if coll_mode == 'create' and not str(setting.get('collection_name') or '').strip():
                raise APIError(f'Name the collection for type “{t["name"]}”.')
            yield f'TYPE : {t["name"]} — {len(t["items"])} objets ; destination : '+(
                'sans collection' if coll_mode == 'none' else
                ('collection existante « '+str(setting.get('collection_name'))+' »' if coll_mode == 'existing'
                 else 'nouvelle collection « '+str(setting.get('collection_name'))+' »'))+'.'
            for item in t['items']:
                if item['id'] not in ids:
                    ids.add(item['id']); selected.append(item)
        yield f'Selection: {len(selected)} distinct objects (deduplicated across types).'
    else:
        chosen = set(selection.get('ids') or [])
        selected = [x for x in inventory['objects'] if x['id'] in chosen]
        if not chosen or len(selected) != len(chosen):
            raise APIError('The selection changed: reload the object list.')
        yield f'Objects: {len(selected)} item(s) selected individually.'
        mappings = {x.get('key'): x for x in (target.get('type_mappings') or [])}
        required = [t for t in inventory['types'] if requires_collection(t)
                    and any(obj['id'] in chosen for obj in t['items'])]
        for t in required:
            setting = mappings.get(t['key'])
            if not setting or setting.get('collection_mode') not in ('create', 'existing'):
                raise APIError(f'A destination collection is required for type “{t["name"]}” (properties to preserve).')
            if setting['collection_mode'] == 'create' and not str(setting.get('collection_name') or '').strip():
                raise APIError(f'Missing collection name for type “{t["name"]}”.')
            yield f'→ {"Simulated creation" if setting["collection_mode"] == "create" else "Utilisation"} de la collection « {setting.get("collection_name")} » pour le type « {t["name"]} ». '

    chosen_ids = {x['id'] for x in selected}
    covered = {t['key'] for t in inventory['types']
               if kind == 'space' or any(obj['id'] in chosen_ids for obj in t['items'])}
    for note in type_decision_notes(inventory, target, covered):
        yield note

    if target.get('space_mode') == 'existing':
        yield f'→ Using Anytwo space “{target["space_name"]}”.'
    else:
        yield f'→ Simulated creation of Anytwo space “{target["space_name"]}”.'
    if kind == 'space':
        for name in sorted(set(additional_collections), key=str.casefold):
            yield f'→ Simulated creation of collection “{name}” (collection or structured type).'
        yield '→ Types without confirmed properties may stay outside collections; when in doubt, a collection is planned to preserve properties.'
    elif kind != 'types':
        if target.get('collection_mode') == 'create':
            yield f'→ Simulated creation of collection “{target["collection_name"]}”.'
        elif target.get('collection_mode') == 'existing':
            yield f'→ Using collection “{target.get("collection_name", "?")}”.'

    files = bool(plan.get('files'))
    follow = bool(plan.get('follow_links')) and kind!='space'
    yield f'OPTIONS : fichiers {"inclus" if files else "ignorés"}, liens {"suivis" if follow else "non suivis"}.'
    if files:
        yield 'FILES: transfer planned, attachments not inspected in this prototype.'
    indexed = {x['id']: x for x in inventory['all']}
    for items in inventory['members'].values():
        indexed.update({x['id']: x for x in items})
    ids = set(indexed)
    from source_views import SourceViews, is_recent_widget_document, is_recent_widget_block, RECENT_WIDGET_TARGETS
    from view_conversion import UnsupportedView
    view_sources=SourceViews(anytype,source_space['id'],inventory)
    queued = deque(selected)
    waiting = {x['id'] for x in selected}
    visited = set()
    ignored = set(RECENT_WIDGET_TARGETS)
    selected_ids = {x['id'] for x in selected}
    extra = 0
    errors = 0
    while queued:
        obj = queued.popleft()
        oid = obj['id']
        waiting.discard(oid)
        if oid in visited or oid in ignored:
            continue
        visited.add(oid)
        try:
            doc = view_sources.document(oid)
            if is_recent_widget_document(doc,obj):
                ignored.add(oid)
                visited.remove(oid)
                extra -= int(oid not in selected_ids)
                continue
            yield f'OBJECT: {obj["name"]} — would be imported.'
            structural=set();view_ids=set()
            for block in doc.get('blocks') or []:
                if not isinstance(block,dict) or block.get('type')!='dataview':continue
                if block.get('object_id'):structural.add(block['object_id'])
                if is_recent_widget_block(block):
                    continue
                if follow:
                    try:view_ids.update(view_sources.matching(doc,block))
                    except (APIError,UnsupportedView,ValueError,TypeError,KeyError) as exc:
                        yield '  ! Inline view documents could not be resolved: '+str(exc)
            indexed.update(view_sources.items)
            for ref in sorted((identify_links(doc, ids, oid)-structural)|view_ids):
                if ref in ignored:
                    continue
                target_name = indexed[ref]['name']
                if ref in visited or ref in waiting:
                    continue
                if follow:
                    queued.append(indexed[ref]); waiting.add(ref)
                    if ref not in selected_ids:
                        extra += 1
                    if ref in view_ids:yield f'  ↳ Document de vue intégrée « {target_name} » : objet ajouté au périmètre.'
                    else:yield f'  ↳ Lien vers « {target_name} » : objet ajouté au périmètre.'
                elif ref not in selected_ids:
                    yield f'  ↳ Lien vers « {target_name} » : non suivi (option désactivée).'
        except APIError as exc:
            errors += 1
            yield f'  ! Impossible d’inspecter les liens : {exc}'
    yield f'REPORT: {len(visited)} object(s) planned, {extra} added through links, {errors} read error(s).'
    if plan.get('import_chats'):
        yield 'Chats: create native chats without source messages, titles or icons.'
    yield from fidelity_notes(plan)
    if plan.get('archive_chats'):
        from chat_archives import histories
        archives=histories(anytype,source_space['id'])
        for chat in archives:
            yield f'CHAT ARCHIVE: {chat["name"]} — {len(chat["messages"])} message(s), one page planned.'
        yield f'CHATS: {len(archives)} additional archive(s), every chat in the source space.'
    else:
        yield 'CHATS: excluded (archives option disabled).'
    yield 'DONE: simulation only. No object was created, modified or downloaded.'
