"""Shared Anytwo destination API for source adapters.

Keep a single implementation in api_clients during the incremental extraction.
These re-exports intentionally preserve the existing public API and tests. Both
source adapters must use this boundary rather than copy target write logic.
Source-specific discovery/conversion remains outside this module.
"""
import re
from api_clients import (
    APIError, Anytwo, target_write, create_space, create_collection,
    create_object, add_membership, list_columns, add_column, set_column_value,
    delete_column, set_markdown, append_markdown, attach_file, get_file_info, create_editor_block,
    local_get, local_binary, unwrap_list, owner_path, _segment,
)

def server_version(api):
    """Read the bundled server version once per import, with a legacy fallback."""
    if not isinstance(api, Anytwo):
        return ()
    try:
        health = local_get(api.port, '/v1/health', timeout=2)
    except APIError:
        return ()
    match = re.search(r'\bv?(\d+)\.(\d+)\.(\d+)\b', str(health.get('version', '')))
    return tuple(map(int, match.groups())) if match else ()

__all__=[
    'APIError','Anytwo','target_write','create_space','create_collection',
    'create_object','add_membership','list_columns','add_column','set_column_value',
    'delete_column','set_markdown','append_markdown','attach_file','get_file_info','create_editor_block',
    'local_get','local_binary','unwrap_list','owner_path','_segment','set_space_icon',
    'create_template','set_default_template','set_type_default_template',
    'account_favorites_dataset','read_dataset_records','add_account_favorites',
    'type_datasets','declare_type_body','declare_object_body',
]


def create_template(api, sid, name, collections, emoji=None, type_key='page', issues=None,
                    icon=''):
    """The native client identifies templates by their reserved collection.

    A template is an object like any other: when the imported type is
    mirrored, its template must BE that type, otherwise the creation button
    of the type offers a page and the new object loses its columns.

    Un type refusé par la destination ne doit pas coûter le template
    lui-même : comme pour un objet ordinaire, il naît alors en page et le
    rapport le dit, au lieu de disparaître de l'import.
    """
    scopes = list(dict.fromkeys([*collections, 'template']))
    # The mark a template shows in the creation button: the emoji of the
    # source template first, else the glyph of its own type. Both travel in
    # the same field, and both are optional — never worth the template.
    mark = str(emoji or icon or '')

    def send(handle, shown):
        properties = {'any': {'name': name}, 'template': {'title': name, 'version': 1}}
        if shown:
            properties['any']['icon'] = shown
        result = target_write(api, f'/spaces/{_segment(sid)}/objects', {
            'type': str(handle or 'page'), 'collections': scopes,
            'initialProperties': properties})
        if not result.get('objectId'):
            raise APIError('Template creation: destination identifier missing.')
        return str(result['objectId'])

    wanted = str(type_key or 'page')
    refused = None
    for handle in ([wanted] if wanted == 'page' else [wanted, 'page']):
        for shown in ([mark, ''] if mark else ['']):
            try:
                return send(handle, shown)
            except APIError as exc:
                if exc.status not in (400, 404, 422):
                    raise
                refused = exc
                note = ('Icon not accepted by the Anytwo API: template created without it'
                        if shown else '')
                if note and issues is not None and note not in issues:
                    issues.append(note)
        if handle != 'page' and issues is not None:
            issues.append('Type “' + wanted + '” refused by Anytwo: object created as a page')
    raise refused if refused else APIError('Template creation failed.')


def set_default_template(api, sid, cid, template_id, *, preserve_existing=False):
    path = f'/spaces/{_segment(sid)}/collections/{_segment(cid)}'
    collection = local_get(api.port, '/v1'+path)
    current = (collection.get('meta') or {}).get('defaultTemplate')
    if preserve_existing and current and current != template_id:
        raise APIError('The destination collection keeps its existing default template.')
    target_write(api, path, {'meta': {'defaultTemplate': template_id}}, method='PATCH')
    saved = local_get(api.port, '/v1'+path)
    if (saved.get('meta') or {}).get('defaultTemplate') != template_id:
        raise APIError('The default template could not be confirmed.')


def set_type_default_template(api, sid, type_handle, template_id):
    """The default template of a type follows the shape of a collection's."""
    path = f'/spaces/{_segment(sid)}/types/{_segment(type_handle)}'
    target_write(api, path, {'meta': {'defaultTemplate': template_id}}, method='PATCH')
    saved = local_get(api.port, '/v1' + path)
    record = saved.get('type') if isinstance(saved.get('type'), dict) else saved
    if (record.get('meta') or {}).get('defaultTemplate') != template_id:
        raise APIError('The default template of the type could not be confirmed.')


def type_record(api, sid, type_handle):
    """One destination type, read fresh."""
    record = local_get(api.port, f'/v1/spaces/{_segment(sid)}/types/{_segment(type_handle)}',
                       timeout=12)
    inner = record.get('type') if isinstance(record.get('type'), dict) else record
    return inner if isinstance(inner, dict) else {}


def collection_record(api, sid, cid):
    """One destination collection, read fresh."""
    record = local_get(api.port, f'/v1/spaces/{_segment(sid)}/collections/{_segment(cid)}',
                       timeout=12)
    inner = record.get('collection') if isinstance(record.get('collection'), dict) else record
    return inner if isinstance(inner, dict) else {}


def type_default_template(api, sid, type_handle):
    """The template a destination type opens on, empty when it has none."""
    return str((type_record(api, sid, type_handle).get('meta') or {}).get('defaultTemplate') or '')


def dress_type(api, sid, type_handle, icon):
    """Give an icon to a type that carries none — never replace one.

    A type the import adopts is the destination's own: its name, its
    columns and its templates stay untouched. The empty icon is the one
    exception, measured in the client: Profile, which the Contacts app
    installs, opens as a blank square in the type picker, and the types
    route accepts `iconCid` on it like on any type this import creates.
    """
    if not icon:
        return False
    if str(type_record(api, sid, type_handle).get('iconCid') or ''):
        return False
    target_write(api, f'/spaces/{_segment(sid)}/types/{_segment(type_handle)}',
                 {'iconCid': str(icon)}, method='PATCH')
    return str(type_record(api, sid, type_handle).get('iconCid') or '') == str(icon)


def type_datasets(api, sid, type_handle):
    """The dataset keys a destination type declares."""
    rows = unwrap_list(local_get(api.port,
        f'/v1/spaces/{_segment(sid)}/types/{_segment(type_handle)}/datasets', timeout=12),
        'datasets')
    return {str(row.get('key') or '') for row in rows if isinstance(row, dict)}


def declare_type_body(api, sid, type_handle):
    """Give a created type the body part, without which its objects hold no text.

    Measured against the destination on 2027-01-02: a type created through
    the types route declares no dataset at all, and every markdown write on
    one of its objects comes back `dataset.not_declared`. The built-in Page
    type carries a `body` part holding the `editor_blocks` dataset, and the
    parts route accepts exactly that part on a type this import created.
    Without it an imported note arrives with its columns and an empty page.
    Returns True when the type declares the body afterwards, whether it
    already did or the part was added here.
    """
    if 'editor_blocks' in type_datasets(api, sid, type_handle):
        return True
    target_write(api, f'/spaces/{_segment(sid)}/types/{_segment(type_handle)}/parts',
                 {'key': 'body', 'name': 'Body', 'ui': {'type': 'document'},
                  'datasets': [{'key': 'editor_blocks', 'module': 'editor',
                                'idRule': 'auto'}]})
    return 'editor_blocks' in type_datasets(api, sid, type_handle)


def declare_object_body(api, sid, oid):
    """Let one object hold a body when its own type declares none.

    The repair the destination itself names in `dataset.not_declared`: the
    built-in Page type is added to the object as a declaring type, and the
    body write that just failed goes through. Used for an object whose type
    the import adopted — such a type belongs to the space, and nothing of it
    is changed here.
    """
    target_write(api, f'/spaces/{_segment(sid)}/properties/{_segment(oid)}/type/page', None)
    return True


def dress_collection(api, sid, cid, icon):
    """Give an icon to a collection that carries none — never replace one."""
    if not icon:
        return False
    if str(collection_record(api, sid, cid).get('iconCid') or ''):
        return False
    target_write(api, f'/spaces/{_segment(sid)}/collections/{_segment(cid)}',
                 {'iconCid': str(icon)}, method='PATCH')
    return str(collection_record(api, sid, cid).get('iconCid') or '') == str(icon)


def set_space_icon(api,sid,name,content,mime):
    """Use the same index-object file URI as the native space icon picker."""
    space=local_get(api.port,f'/v1/spaces/{_segment(sid)}')
    oid=space.get('spaceIndexObjectId')
    if not oid:raise APIError('The space index object is unavailable for its icon.')
    fid=attach_file(api,sid,oid,name,content,mime)
    target_write(api,f'/spaces/{_segment(sid)}',{'iconCid':f'any://f/{sid}/{fid}'},method='PATCH')
    return fid


def next_overview_position(previous):
    # Lexid positions use printable ASCII excluding quote and backslash.
    alphabet = ''.join(chr(code) for code in range(33, 127) if chr(code) not in ('"', '\\'))
    if not previous:
        return 'H!#,'
    if any(char not in alphabet for char in previous):
        raise APIError('Unknown Overview widget position')
    pad = (-len(previous)) % 4
    if pad:
        return previous + '!' * (pad - 1) + '#'
    digits = [alphabet.index(char) for char in previous]
    carry, digits[-1] = divmod(max(0, digits[-1] - 1) + 100, len(alphabet) - 1)
    digits[-1] += 1
    for index in range(len(digits) - 2, -1, -1):
        carry, digits[index] = divmod(digits[index] + carry, len(alphabet))
    if carry:
        return next_overview_position(previous + '!!!#')
    return ''.join(alphabet[digit] for digit in digits)


def add_overview_widgets(api, sid, widgets):
    """Append mapped page and collection widgets to the installed Overview."""
    space = f'/spaces/{_segment(sid)}'
    bundle_id = 'system:overview/v1'
    try:
        bundle = local_get(api.port, f'/v1{space}/bundles/{_segment(bundle_id)}').get('bundle', {})
    except APIError as exc:
        if exc.status != 404:
            raise
        setup = target_write(api, '/catalog/overview/setup', {'spaceId': sid})
        bundle = next((entry['bundle'] for entry in setup.get('bundles', [])
                       if entry.get('bundle', {}).get('id') == bundle_id), {})
    root = bundle.get('rootId')
    if not root:
        raise APIError('Overview unavailable: module id not found')
    parts = local_get(api.port, f'/v1{space}/types/{_segment(root)}/parts').get('parts', [])
    dataset = next((ds['collection'] for part in parts if part.get('key') == 'entries'
                    for ds in part.get('datasets', []) if ds.get('key') == 'entries'
                    and ds.get('module') == 'records' and ds.get('collection')), None)
    if not dataset:
        raise APIError('Overview unavailable: widget dataset not found')

    def read_rows():
        rows = {}
        offset = 0
        for _ in range(100):
            result = local_get(api.port, f'/v1{space}/query', method='POST', body={
                'objectId': root, 'dataset': dataset, 'sort': ['id'], 'offset': offset, 'limit': 200})
            batch = unwrap_list(result)
            if not batch or any(row['id'] in rows for row in batch):
                if result.get('hasNext') or batch:
                    raise APIError('Overview widget pagination incomplete')
                return rows
            rows.update((row['id'], row) for row in batch)
            if not result.get('hasNext') and len(batch) < 200:
                return rows
            offset += len(batch)
        raise APIError('Too many Overview widgets: read stopped')

    existing = read_rows()
    position = max((row.get('pos') or '' for row in existing.values()), default='')
    records, expected, results = [], {}, []
    for widget in widgets:
        widget_id = 'w:' + widget['kind'] + ':' + widget['target_id']
        old = existing.get(widget_id)
        if old is not None and not old.get('removed'):
            results.append({**widget, 'layout': old.get('layout') or 'views', 'status': 'existing'})
            continue
        position = next_overview_position(position)
        layout = 'link' if widget['layout'] == 'link' else None
        fields = {'pos': position, 'removed': False}
        if layout:
            fields['layout'] = layout
        ops = [{'type': '$set', 'path': key, 'value': value} for key, value in fields.items()]
        if layout is None and old is not None and 'layout' in old:
            ops.append({'type': '$unset', 'path': 'layout'})
        records.append({'id': widget_id, 'upsert': True, 'ops': ops})
        expected[widget_id] = {**fields, 'layout': layout}
        results.append({**widget, 'status': 'created'})
    if records:
        result = target_write(api, space+'/modify', {'objectId': root, 'dataset': dataset, 'records': records})
        if result.get('rejections'):
            raise APIError('Anytwo rejected one or more Overview widgets')
        saved = read_rows()
        for widget_id, fields in expected.items():
            actual = saved.get(widget_id, {})
            if any(actual.get(key) != value for key, value in fields.items()):
                raise APIError('A widget added to Overview could not be confirmed')
    return results
def account_favorites_dataset(api):
    """Locate the favourites of the account, which no space owns.

    Measured against a running Anytwo on 2026-12-31: `/v1/account` names the
    technical space of the account, the `favorites/v1` bundle lives there, and
    its `entries` dataset takes one record per favourite, keyed by the
    `any://o/<space>/<object>` address of the starred object. Starring is
    therefore account level and crosses every space, exactly like the starred
    list at the top of the sidebar.
    """
    account = local_get(api.port, '/v1/account')
    tech = str(account.get('techSpaceId') or '')
    if not tech:
        raise APIError('Technical space of the account not found: favourites not carried over.')
    space = f'/spaces/{_segment(tech)}'
    bundle = local_get(api.port, f'/v1{space}/bundles/{_segment("favorites/v1")}').get('bundle', {})
    root = bundle.get('rootId')
    if not root:
        raise APIError('Favourites unavailable: module identifier not found')
    parts = local_get(api.port, f'/v1{space}/types/{_segment(root)}/parts').get('parts', [])
    dataset = next((ds['collection'] for part in parts if part.get('key') == 'entries'
                    for ds in part.get('datasets', []) if ds.get('key') == 'entries'
                    and ds.get('module') == 'records' and ds.get('collection')), None)
    if not dataset:
        raise APIError('Favourites unavailable: dataset not found')
    return space, root, dataset


def read_dataset_records(api, space, root, dataset, incomplete, too_many):
    """Read a whole records dataset, page by page, with its own error words."""
    rows = {}
    offset = 0
    for _ in range(100):
        result = local_get(api.port, f'/v1{space}/query', method='POST', body={
            'objectId': root, 'dataset': dataset, 'sort': ['id'], 'offset': offset, 'limit': 200})
        batch = unwrap_list(result)
        if not batch or any(row['id'] in rows for row in batch):
            if result.get('hasNext') or batch:
                raise APIError(incomplete)
            return rows
        rows.update((row['id'], row) for row in batch)
        if not result.get('hasNext') and len(batch) < 200:
            return rows
        offset += len(batch)
    raise APIError(too_many)


def add_account_favorites(api, sid, favorites):
    """Star the imported copies of the objects the source had starred.

    The row is keyed by the address of the destination object, so importing
    the same object twice stars it once. A row the user unstarred by hand
    carries `removed: true`: re-importing a starred object revives it, which
    is what the second import is asking for. `name` is written because the
    sidebar keeps its own copy of it; the icon stays the object's own.
    """
    space, root, dataset = account_favorites_dataset(api)
    existing = read_dataset_records(api, space, root, dataset,
                                    'Incomplete pagination of the favourites',
                                    'Too many favourites: reading stopped')
    position = max((row.get('pos') or '' for row in existing.values()), default='')
    records, expected, results = [], {}, []
    for favorite in favorites:
        entry_id = 'any://o/' + sid + '/' + favorite['target_id']
        old = existing.get(entry_id)
        if old is not None and not old.get('removed'):
            results.append({**favorite, 'status': 'existing'})
            continue
        position = next_overview_position(position)
        fields = {'parentId': '', 'pos': position, 'removed': False,
                  'name': str(favorite.get('name') or '')}
        records.append({'id': entry_id, 'upsert': True, 'ops': [
            {'type': '$set', 'path': key, 'value': value} for key, value in fields.items()]})
        expected[entry_id] = fields
        results.append({**favorite, 'status': 'created'})
    if records:
        result = target_write(api, space+'/modify', {'objectId': root, 'dataset': dataset, 'records': records})
        if result.get('rejections'):
            raise APIError('Anytwo refused one or more favourites')
        saved = read_dataset_records(api, space, root, dataset,
                                     'Incomplete pagination of the favourites',
                                     'Too many favourites: reading stopped')
        for entry_id, fields in expected.items():
            actual = saved.get(entry_id, {})
            if any(actual.get(key) != value for key, value in fields.items()):
                raise APIError('An added favourite could not be confirmed')
    return results
