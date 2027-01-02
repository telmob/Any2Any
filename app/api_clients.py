"""API clients for Anytype v2 (read only) and Anytwo v1 (opt-in write)."""
from __future__ import annotations

from app_version import VERSION
import csv
import io
import os
import json
import re
import socket
import threading
import time
from contextlib import contextmanager
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


class APIError(Exception):
    def __init__(self, message: str, status: int = 0, *, not_sent: bool = False):
        super().__init__(message)
        self.status = status
        # True only when the request provably never reached the local engine.
        self.not_sent = not_sent


class FileUnavailable(APIError):
    """The source accepted the request but never served the bytes.

    Anytype answers for a file whose payload was never downloaded on this
    device by holding the connection open. Treat it as a missing file, not as
    a broken API: the import continues and the report names the file.
    """


def connection_refused(exc) -> bool:
    """A refused loopback connection carried no request: the outcome is known."""
    return isinstance(getattr(exc, 'reason', exc), ConnectionRefusedError)


def timed_out(exc) -> bool:
    """No answer within the deadline, whether raised bare or wrapped by urllib."""
    return isinstance(getattr(exc, 'reason', exc), (socket.timeout, TimeoutError))


_IO_CONTEXT = threading.local()


@contextmanager
def cancellable_io(check, *, on_error=None):
    previous = getattr(_IO_CONTEXT, 'check', None)
    previous_error = getattr(_IO_CONTEXT, 'on_error', None)
    _IO_CONTEXT.check = check
    if on_error is not None:
        _IO_CONTEXT.on_error = on_error
    try:
        yield
    finally:
        _IO_CONTEXT.check = previous
        _IO_CONTEXT.on_error = previous_error


def observe_io_error(error, port):
    observer = getattr(_IO_CONTEXT, 'on_error', None)
    if observer:
        observer(error, port)
    return error


def check_io():
    check = getattr(_IO_CONTEXT, 'check', None)
    if check:
        check()


# A local engine that answers nothing once usually answers the next request:
# the client was busy with a save, a sync or a compaction. Giving up on the
# first silence cost one import 972 objects, so a read is asked again, and so
# is a write the call provably never delivered.
LOCAL_ATTEMPTS = 3
LOCAL_RETRY_PAUSE = 0.6
IDEMPOTENT_METHODS = frozenset({'GET', 'HEAD', 'OPTIONS'})


def retry_reason(exc, method, *, retry_writes=False):
    """Why this failure may be asked again, or an empty string.

    A refused connection carried no request: the outcome is known and the
    call can be repeated whatever its method. A deadline without an answer
    is only repeatable for a read, since a write may well have been applied
    on the other side — unless the caller states that repeating it writes
    the same thing twice for the same result.
    """
    if getattr(exc, 'status', 0):
        return ''
    if getattr(exc, 'not_sent', False):
        return 'no connection'
    if str(method).upper() in IDEMPOTENT_METHODS or retry_writes:
        return 'no answer'
    return ''


def local_get(port: int, path: str, *, method='GET', body: dict | None = None,
              headers: dict | None = None, timeout=3.0, attempts=None,
              retry_writes=False) -> Any:
    """One call to a local engine, asked again when the silence allows it."""
    budget = max(1, int(attempts if attempts is not None else LOCAL_ATTEMPTS))
    for attempt in range(1, budget + 1):
        try:
            return local_once(port, path, method=method, body=body,
                              headers=headers, timeout=timeout)
        except APIError as exc:
            if attempt >= budget or not retry_reason(exc, method, retry_writes=retry_writes):
                raise
            check_io()
            time.sleep(LOCAL_RETRY_PAUSE * attempt)


def local_once(port: int, path: str, *, method='GET', body: dict | None = None,
               headers: dict | None = None, timeout=3.0) -> Any:
    check_io()
    if not (1 <= int(port) <= 65535):
        raise APIError('Port invalide.')
    url = f'http://127.0.0.1:{int(port)}{path}'
    data = json.dumps(body).encode('utf-8') if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'Accept': 'application/json', 'User-Agent': f'Any2Any/{VERSION}',
                                          **({'Content-Type': 'application/json'} if body is not None else {}),
                                          **(headers or {})})
    try:
        # Requests to the local engines must not traverse configured HTTP proxies.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as response:
            content = response.read(16 * 1024 * 1024)
            if not content:
                return {}
            return json.loads(content.decode('utf-8'))
    except urllib.error.HTTPError as exc:
        snippet = exc.read(500).decode('utf-8', 'replace')
        try:
            detail = json.loads(snippet)
            snippet = detail.get('message') or detail.get('error') or snippet
        except (ValueError, AttributeError):
            pass
        raise APIError(f'HTTP {exc.code} : {snippet}', exc.code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
        raise observe_io_error(APIError(f'Connection failed: {exc}', not_sent=connection_refused(exc)), port) from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise APIError('Non-JSON response: incorrect address or port.') from exc


def unwrap_list(payload: Any, *keys: str) -> list[dict]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in (*keys, 'data', 'items', 'results', 'records'):
            value = payload.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    raise APIError('Unexpected list structure in the API response.')


def item_id(row):
    return str(row.get('id') or row.get('object_id') or row.get('objectId') or
               row.get('spaceId') or row.get('space_id') or row.get('collectionId') or row.get('collection_id') or '')


def item_name(row):
    p = row.get('properties')
    if not row.get('name') and isinstance(p, dict):
        name = p.get('name', '')
    elif not row.get('name') and isinstance(p, list):
        name = next((x.get('text') or x.get('value') for x in p
                     if x.get('key') == 'name' or x.get('name') == 'Name'), '')
    else:
        name = row.get('name')
    if isinstance(name, dict):
        name = name.get('text') or name.get('value')
    return str(name or row.get('snippet') or '(Untitled)')


def type_key(obj):
    """Normalize v2 string keys and legacy objects with a nested type descriptor."""
    val = obj.get('type') or obj.get('type_key') or obj.get('typeKey') or obj.get('layout') or ''
    if isinstance(val, dict):
        val = val.get('key') or val.get('api_key') or val.get('id') or val.get('name') or ''
    return str(val).strip()


def sort_named(rows):
    return sorted(rows, key=lambda row: (row['name'].casefold(), row['id']))


def is_one_to_one_space(row):
    """Conservative: only rely on explicit flags/kinds, never guesses from names."""
    flags = ('is_one_to_one', 'isOneToOne', 'is_direct_chat', 'isDirectChat', 'is_dm', 'isDm')
    if any(row.get(flag) is True for flag in flags):
        return True
    kind = str(row.get('space_type') or row.get('spaceType') or row.get('kind') or '').casefold()
    return kind in ('one_to_one', 'one-to-one', 'direct_chat', 'direct', 'dm', 'private_chat')


# Source property -> the state it marks, for the hidden reading passes.
HIDDEN_STATES = (('archived', 'archived'), ('is_deleted', 'bin'))

# Anytype keeps every file as an object of its own, and no list endpoint ever
# returns one: the orphan sweep has to ask for each of these types by name.
FILE_OBJECT_TYPES = ('image', 'file', 'video', 'audio', 'pdf')


def clean_items(rows, state=''):
    """Normalize a list payload. `state` tags rows read from a hidden pass
    ('archived' or 'bin'); without it the archived flags still filter, which
    keeps every existing list endpoint behaving exactly as before."""
    result = []
    seen = set()
    for obj in rows:
        id_ = item_id(obj)
        if not id_ or id_ in seen:
            continue
        if not state and (obj.get('archived') or obj.get('is_deleted')):
            continue
        seen.add(id_)
        result.append({'id': id_, 'name': item_name(obj),
                       'type': type_key(obj),
                       'layout': obj.get('layout') or '',
                       'state': state,
                       'raw': obj})
    return result


def paginated(port, path, key, *, method='GET', body=None, max_pages=500):
    rows = []
    offset = 0
    page_size = 200
    last = None
    for _ in range(max_pages):
        sep = '&' if '?' in path else '?'
        res = local_get(port, f'{path}{sep}offset={offset}&limit={page_size}',
                        method=method, body=body,
                        headers={'Authorization': f'Bearer {key}'} if key else None, timeout=12)
        batch = unwrap_list(res, 'spaces', 'objects', 'collections')
        rows.extend(batch)
        if isinstance(res, dict):
            has_more = res.get('has_more', res.get('hasMore'))
            total = res.get('total')
            if has_more is False or (isinstance(total, int) and offset + len(batch) >= total):
                return rows
            if has_more is None and len(batch) < page_size:
                return rows
        elif len(batch) < page_size:
            return rows
        if not batch:
            return rows
        ids = tuple(item_id(x) for x in batch)
        if ids == last:
            raise APIError('Pagination stalled: API returned the same page again.')
        last = ids
        offset += len(batch)
    raise APIError('Too many pages: incomplete loading, operation stopped.')


@dataclass
class Anytype:
    port: int = 31009
    key: str = ''

    def check(self) -> dict:
        try:
            data = local_get(self.port, '/v2/spaces',
                             headers={'Authorization': f'Bearer {self.key}'} if self.key else None)
            unwrap_list(data, 'spaces')
            return {'state': 'ok' if self.key else 'needs_auth', 'detail': 'API connected, access granted.' if self.key else 'API key required.'}
        except APIError as e:
            if e.status == 401:
                return {'state': 'needs_auth', 'detail': 'Anytype is open but asks for authorization.'}
            if e.status == 403:
                return {'state': 'needs_auth', 'detail': 'Access denied: check Anytype permissions.'}
            return {'state': 'error', 'detail': str(e)}

    def request(self, path, *, method='GET', body=None, timeout=12):
        if not self.key:
            raise APIError('Pair Anytype first to obtain an API key.')
        return local_get(self.port, f'/v2{path}', method=method, body=body,
                         headers={'Authorization': f'Bearer {self.key}'}, timeout=timeout)

    def challenge(self):
        return local_get(self.port, '/v2/auth/challenges', method='POST',
                         body={'app_name': 'Anytype-Anytwo Importer'}, timeout=8)

    def finish_pairing(self, challenge_id, code):
        return local_get(self.port, '/v2/auth/api_keys', method='POST',
                         body={'challenge_id': challenge_id, 'code': code}, timeout=10)

    def spaces(self):
        rows = paginated(self.port, '/v2/spaces?ids=full', self.key)
        return sort_named([{'id': item_id(x), 'name': item_name(x),
                            **({'icon_image':x['icon_image']} if isinstance(x.get('icon_image'),str) and x['icon_image'] else {})}
                           for x in rows if item_id(x) and not is_one_to_one_space(x)])

    def types(self, space_id):
        sid = urllib.parse.quote(space_id, safe='')
        rows = paginated(self.port, f'/v2/spaces/{sid}/types', self.key)
        result = []
        for x in rows:
            key = str(x.get('key') or x.get('api_key') or x.get('type_key') or x.get('id') or '').strip()
            if key:
                result.append({'id': str(x.get('id') or key), 'key': key,
                               'name': str(x.get('plural_name') or item_name(x)),
                               'layout': x.get('layout') or '',
                               'property_definitions': x.get('property_definitions'),
                               'properties': x.get('properties')})
        return sort_named(result)

    def type_detail(self, space_id, type_key):
        sid = urllib.parse.quote(space_id, safe='')
        key = urllib.parse.quote(type_key, safe='')
        return self.request(f'/spaces/{sid}/types/{key}')

    def search(self, space_id, filters):
        sid = urllib.parse.quote(space_id, safe='')
        return paginated(self.port, f'/v2/spaces/{sid}/search', self.key,
                         method='POST', body={'filters': filters})

    def hidden_objects(self, space_id):
        """Archived objects and the bin, tagged with the state they came in.

        Anytype keeps both out of every list endpoint: on a space with 985 live
        objects and 3 archived, `GET /objects` and a search filtered on
        `archived == false` both answer 985, and the archived ones surface only
        through an explicit `archived == true` (or `is_deleted == true`) filter.
        An Anytype build that rejects the filter is not an error: the pass is
        skipped and the import keeps going.
        """
        rows = []
        for prop, state in HIDDEN_STATES:
            try:
                batch = self.search(space_id, [{'property': prop,
                                                'condition': 'equal', 'value': True}])
            except APIError as exc:
                if exc.status in (400, 404, 422):
                    continue
                raise
            rows.extend(clean_items(batch, state))
        return rows

    def objects(self, space_id, include_hidden=False):
        sid = urllib.parse.quote(space_id, safe='')
        rows = clean_items(paginated(self.port, f'/v2/spaces/{sid}/objects', self.key))
        if not include_hidden:
            return rows
        known = {row['id'] for row in rows}
        return rows + [row for row in self.hidden_objects(space_id)
                       if row['id'] not in known]

    def members(self, space_id, collection_id):
        sid = urllib.parse.quote(space_id, safe='')
        cid = urllib.parse.quote(collection_id, safe='')
        rows = paginated(self.port, f'/v2/spaces/{sid}/collections/{cid}/objects', self.key)
        return clean_items(rows)

    def widgets(self, space_id):
        sid = urllib.parse.quote(space_id, safe='')
        return paginated(self.port, f'/v2/spaces/{sid}/widgets', self.key)

    def starred(self, space_id):
        """Ids of the objects the user starred in Anytype.

        Measured against a paired Anytype on 2026-12-31: the favourite is a
        checkbox property named `starred` and it travels in no list payload,
        so it takes a search pass of its own. A build that refuses the filter
        is not an error: the pass is skipped and the import keeps going
        without favourites.
        """
        try:
            rows = self.search(space_id, [{'property': 'starred',
                                           'condition': 'equal', 'value': True}])
        except APIError as exc:
            if exc.status in (400, 404, 422):
                return []
            raise
        return [row['id'] for row in clean_items(rows)]

    def file_objects(self, space_id):
        """Every file object of the space, which no list payload announces.

        Measured against a paired Anytype on 2026-12-31: a space whose
        `GET /objects` answers 985 holds 2130 images, 929 files, 245 videos
        and 1 audio, and not one of them travels in that payload. A file
        therefore arrives at the destination only because a block, a
        property, an icon or a cover names it; the rest are invisible.
        A type this build does not declare is refused (400) instead of
        answered empty, so a refusal skips that type and the pass goes on.
        """
        rows = []
        seen = set()
        for key in FILE_OBJECT_TYPES:
            try:
                batch = self.search(space_id, [{'property': 'type',
                                                'condition': 'equal', 'value': key}])
            except APIError as exc:
                if exc.status in (400, 404, 422):
                    continue
                raise
            for row in clean_items(batch):
                if row['id'] in seen:
                    continue
                seen.add(row['id'])
                rows.append({**row, 'type': row.get('type') or key})
        return rows

    def templates(self, space_id):
        sid = urllib.parse.quote(space_id, safe='')
        return paginated(self.port, f'/v2/spaces/{sid}/templates?ids=full', self.key)

    def object_detail(self, space_id, object_id):
        sid = urllib.parse.quote(space_id, safe='')
        oid = urllib.parse.quote(object_id, safe='')
        return self.request(f'/spaces/{sid}/objects/{oid}?ids=full')


# Poignées que le client ne propose jamais derrière un bouton de création :
# elles décrivent l'espace, pas son contenu.
SYSTEM_TARGET_TYPES = {'template', 'dataview', 'objecttype', 'object_type', 'relation',
                       'relationoption', 'space', 'spaceview', 'spaceindex', 'miniapp',
                       'bin', 'chat', 'chatderived', 'participant', 'date', 'dashboard',
                       'collection', 'type', 'file', 'image', 'video', 'audio', 'pdf',
                       # "No type: import as a page" already offers the page.
                       'page', 'any'}

# The core types every Anytwo space carries before anything is created in it.
# The screen always offers them: a space still to be created has no list to
# read, and an existing space has them anyway. The handle is the xKey, which
# the mirror resolves as well as the id of a listed type. Note is not one of
# them: a space only has a Note type when something created it, so it is
# offered only when the space lists it.
BUILTIN_TARGET_TYPES = (('task', 'Task'), ('bookmark', 'Bookmark'), ('profile', 'Profile'))


def with_builtin_types(rows):
    """The core types, added to the ones the space listed itself.

    A real row always wins: it carries the id and the name the space gives
    the type, renamed or not. The others are known handles that the
    destination resolves at import time; if it lacks one, the report says so
    and the source type is recreated.
    """
    known = {str(row.get('key') or '').casefold() for row in rows}
    known.update(str(row.get('name') or '').casefold() for row in rows)
    return list(rows) + [{'id': key, 'key': key, 'name': name, 'builtin': True}
                         for key, name in BUILTIN_TARGET_TYPES
                         if key not in known and name.casefold() not in known]


# The Contacts mini app is not a type. Its root object is a hidden type row
# named "Contacts" with no xKey, which is why it never reached the list. A
# contact is a Profile filed under the app's "contact" collection, or under
# one of its children ("person", "organization"), whose membership rolls up
# to "contact". Those are the destinations offered here. The xKeys below are
# the ones the app installs; a collection whose default type is profile is
# recognised too, whatever its xKey.
CONTACT_COLLECTIONS = (('contact', 0), ('person', 1), ('organization', 2))
CONTACT_XKEY_ALIASES = {'contact': 'contact', 'contacts': 'contact',
                        'person': 'person', 'people': 'person', 'persons': 'person',
                        'organization': 'organization', 'organizations': 'organization',
                        'organisation': 'organization', 'organisations': 'organization'}


def _collection_default_type(row):
    meta = row.get('meta')
    if isinstance(meta, dict):
        return str(meta.get('defaultType') or meta.get('default_type') or '').casefold()
    return str(row.get('defaultType') or row.get('default_type') or '').casefold()


def contact_lookup(port, space_id, types):
    """Contacts app destinations and, when there are none, the reason why.

    Returns (rows, reason). rows is [] when the space has no Contacts app;
    reason then says which step found nothing, so the screen can say it
    instead of silently dropping the app.
    """
    profile = next((row for row in types if str(row.get('key') or '').casefold() == 'profile'), None)
    if not profile:
        # The Profile type is a core type: the mirror resolves its xKey.
        profile = {'id': 'profile', 'key': 'profile', 'name': 'Profile'}
    sid = urllib.parse.quote(space_id, safe='')
    try:
        rows = unwrap_list(local_get(port, f'/v1/spaces/{sid}/collections', timeout=15), 'collections')
    except (APIError, OSError, ValueError) as exc:
        return [], f'Contacts app: the collections of this space could not be read ({exc}).'
    found = {}
    for row in rows:
        if not item_id(row) or row.get('hidden'):
            continue
        xkey = str(row.get('xKey') or row.get('x_key') or row.get('key') or '').casefold()
        role = CONTACT_XKEY_ALIASES.get(xkey)
        if role is None and _collection_default_type(row) == 'profile' and not row.get('parentId'):
            role = 'contact'
        if role and role not in found:
            found[role] = {'id': str(item_id(row)), 'name': item_name(row) or role.title()}
    if not found:
        return [], ('Contacts app: this space has no Contacts collection. '
                    'Add the Contacts app to the space in Anytwo, then reload the list.')
    result = []
    for role, _order in sorted(CONTACT_COLLECTIONS, key=lambda pair: pair[1]):
        if role not in found:
            continue
        collection = found[role]
        result.append({'id': profile['id'], 'value': 'contacts:' + role, 'key': 'profile',
                       'name': collection['name'], 'type_name': profile.get('name') or 'Profile',
                       'app': 'contacts', 'collection_id': collection['id'],
                       'collection_name': collection['name']})
    return result, ''


def contact_destinations(port, space_id, types):
    """Contacts app destinations for the type screen, or [] when absent."""
    return contact_lookup(port, space_id, types)[0]


# The mini apps and collections every import space is given. The importer
# sets these apps up in the destination before anything is created (see
# ensure_apps), so the screen offers them for an existing space and for one
# still to be created alike. Each row: screen value, app, label, type xKey,
# type name, collection xKey (None: the type alone is the destination).
# Projects have no type of their own in the Tasks app: they are pages filed
# under the "project" collection.
APP_DESTINATIONS = (
    ('app:tasks', 'tasks', 'Tasks', 'task', 'Task', None),
    ('app:bookmarks', 'bookmarks', 'Bookmarks', 'bookmark', 'Bookmark', None),
    ('app:contacts', 'contacts', 'Contacts', 'profile', 'Profile', 'contact'),
    ('app:areas', 'tasks', 'Areas', 'page', 'Page', 'area'),
    ('app:projects', 'tasks', 'Projects', 'page', 'Page', 'project'),
    ('app:people', 'contacts', 'People', 'profile', 'Profile', 'person'),
    ('app:organisations', 'contacts', 'Organisations', 'profile', 'Profile', 'organization'),
)

# The rows the screen labels "Mini app": the app itself, not one of its
# collections. Contacts is the Contacts app, whose root collection is
# "contact"; Areas, Projects, People and Organisations are collections.
MINIAPP_ROWS = {'app:tasks', 'app:bookmarks', 'app:contacts'}

# Catalog usecases set up in every destination, in this order. "people"
# brings the Profile type and the People / Organisations collections,
# "contact" the Contacts collection and "contacts" the Contacts mini app.
APP_USECASES = ('tasks', 'bookmarks', 'people', 'contact', 'contacts', 'collections')

# A usecase is already there when the space lists these collection xKeys.
APP_MARKERS = {'tasks': ('project', 'area'), 'bookmarks': ('bookmark_folder',),
               'people': ('person', 'organization'), 'contact': ('contact',)}


def collection_index(rows):
    """Destination collections by xKey (lowercase), hidden ones excluded."""
    index = {}
    for row in rows or []:
        if not item_id(row) or row.get('hidden'):
            continue
        xkey = str(row.get('xKey') or row.get('x_key') or row.get('key') or '').casefold()
        if xkey and xkey not in index:
            index[xkey] = {'id': str(item_id(row)), 'name': item_name(row) or xkey}
    return index


def app_destinations(types, collections=None):
    """The mini app rows of the type screen, whatever the space holds yet.

    A type or collection the space already lists lends its id and its name;
    otherwise the xKey stands in and is resolved at import time, after
    ensure_apps has installed the apps.
    """
    by_key = {str(row.get('key') or '').casefold(): row for row in types or []
              if not row.get('app')}
    index = collection_index(collections) if collections is not None else {}
    rows = []
    for value, app, label, tkey, tname, cxkey in APP_DESTINATIONS:
        listed = by_key.get(tkey) or {}
        row = {'value': value, 'id': str(listed.get('id') or tkey), 'key': tkey,
               'name': label, 'type_name': str(listed.get('name') or tname), 'app': app,
               'miniapp': value in MINIAPP_ROWS}
        if cxkey:
            found = index.get(cxkey) or {}
            row.update({'collection_xkey': cxkey, 'collection_id': found.get('id', ''),
                        'collection_name': found.get('name') or label})
        rows.append(row)
    return rows


def destination_rows(types, collections=None):
    """Everything the type screen offers: the space's own types, Profile, and
    the mini app rows. Task and Bookmark are offered through their apps only,
    so they do not appear twice."""
    app_keys = {'task', 'bookmark'}
    own = [row for row in with_builtin_types(types)
           if str(row.get('key') or '').casefold() not in app_keys]
    return sort_named(own) + app_destinations(types, collections)


def ensure_apps(api, sid, usecases=APP_USECASES):
    """Set the Tasks, Bookmarks and Contacts mini apps up in the destination.

    Returns (installed, notes). An app the space already has is left alone:
    its collections are already listed. A refusal costs nothing but a note;
    the import goes on and the report says which app is missing.
    """
    try:
        rows = unwrap_list(local_get(api.port, f'/v1/spaces/{_segment(sid)}/collections',
                                     timeout=15), 'collections')
        present = set(collection_index(rows))
    except (APIError, OSError, ValueError):
        present = set()
    installed, notes = [], []
    for usecase in usecases:
        markers = APP_MARKERS.get(usecase)
        if markers and all(marker in present for marker in markers):
            continue
        if usecase == 'contacts' and 'contact' not in installed and 'contact' in present:
            continue
        try:
            target_write(api, f'/catalog/{_segment(usecase)}/setup', {'spaceId': sid}, timeout=60)
            installed.append(usecase)
        except APIError as exc:
            if exc.status == 409:
                continue
            notes.append('Mini app "' + usecase + '" not set up in the destination: ' + str(exc))
    return installed, notes


# Installed is not shown. The sidebar draws an app from the `miniapp` values
# of its root (`hidden`, and `pos`, the lexid position the client allocates);
# the Collections app lists the collections that are not hidden.
SHOWN_APP_BUNDLES = (('system:tasks/v1', 'Tasks'), ('system:bookmarks/v1', 'Bookmarks'),
                     ('system:contacts/v1', 'Contacts'))
SHOWN_COLLECTIONS = ('area', 'project', 'person', 'organization', 'contact')


def _after(position):
    """A lexid that sorts after `position` (the last app of the sidebar)."""
    return (position or 'P') + 'V'


def show_apps(api, sid):
    """Show Tasks, Bookmarks and Contacts in the sidebar, and the app
    collections (Areas, Projects, People, Organisations, Contacts).

    Returns (shown, notes). Nothing already visible is touched: a root with a
    position keeps it, a visible collection is left alone. A refusal is a
    note in the report, never the end of the import.
    """
    space = f'/spaces/{_segment(sid)}'
    shown, notes = [], []
    try:
        roots = unwrap_list(local_get(api.port, f'/v1{space}/objects/query', method='POST',
                                      body={'filter': {'any.collections': 'miniapp'}, 'limit': 200},
                                      timeout=15), 'records')
    except (APIError, OSError, ValueError) as exc:
        roots = []
        notes.append('Mini apps not shown in the sidebar: their roots could not be read (' + str(exc) + ')')
    by_bundle = {}
    last = ''
    for row in roots:
        values = row.get('miniapp') if isinstance(row.get('miniapp'), dict) else {}
        if values.get('bundle'):
            by_bundle.setdefault(str(values['bundle']), (row, values))
        if values.get('pos') and str(values['pos']) > last:
            last = str(values['pos'])
    for bundle, label in SHOWN_APP_BUNDLES:
        found = by_bundle.get(bundle)
        if not found:
            if roots:
                notes.append('Mini app ' + label + ' not found in the destination: not shown in the sidebar')
            continue
        row, values = found
        patch = {}
        if values.get('hidden') is True:
            patch['hidden'] = False
        if not values.get('pos'):
            last = _after(last)
            patch['pos'] = last
        if not patch:
            continue
        try:
            target_write(api, f'{space}/properties/{_segment(str(item_id(row)))}/set/miniapp',
                         {'patch': patch})
            shown.append(label)
        except APIError as exc:
            notes.append('Mini app ' + label + ' not shown in the sidebar: ' + str(exc))
    try:
        rows = unwrap_list(local_get(api.port, f'/v1{space}/collections', timeout=15), 'collections')
    except (APIError, OSError, ValueError) as exc:
        rows = []
        notes.append('App collections not shown: the collections could not be read (' + str(exc) + ')')
    for row in rows:
        xkey = str(row.get('xKey') or row.get('x_key') or '').casefold()
        if xkey not in SHOWN_COLLECTIONS or row.get('hidden') is not True or not item_id(row):
            continue
        try:
            target_write(api, f'{space}/collections/{_segment(str(item_id(row)))}',
                         {'hidden': False}, method='PATCH')
            shown.append(item_name(row) or xkey)
        except APIError as exc:
            notes.append('Collection ' + (item_name(row) or xkey) + ' not shown: ' + str(exc))
    return shown, notes


def app_collection_ids(api, sid):
    """Destination collections by xKey, read after the apps are set up."""
    rows = unwrap_list(local_get(api.port, f'/v1/spaces/{_segment(sid)}/collections',
                                 timeout=15), 'collections')
    return collection_index(rows)


@dataclass
class Anytwo:
    port: int

    def spaces(self):
        data = local_get(self.port, '/v1/spaces', timeout=3, attempts=1)
        rows = unwrap_list(data, 'spaces')
        return sort_named([{'id': item_id(x), 'name': item_name(x)} for x in rows
                           if item_id(x) and str(x.get('status') or 'active').lower() not in ('deleted','deleting','removed','left','archived')
                           and not any(x.get(k) is True for k in ('deleted','isDeleted','is_deleted','isRemoved','is_removed'))
                           and not item_name(x).strip().startswith('_')
                           and item_name(x).strip().casefold() != 'bao'])

    def types(self, space_id):
        """The types this space already offers, for a source type to land in.

        These are the types the client shows behind its create button: no
        system objects, no hidden types. Profile is added, since every space
        carries it, and so are the mini app rows (Tasks, Projects, Bookmarks,
        Contacts, People, Organisations): the importer sets those apps up in
        the destination before it writes anything.
        """
        return self.types_with_notes(space_id)[0]

    def types_with_notes(self, space_id):
        """types(), plus the notes the screen shows under the list."""
        sid = urllib.parse.quote(space_id, safe='')
        rows = unwrap_list(local_get(self.port, f'/v1/spaces/{sid}/types', timeout=15), 'types')
        result = []
        for x in rows:
            identifier = str(item_id(x) or '')
            xkey = str(x.get('xKey') or x.get('x_key') or x.get('key') or '')
            if not identifier or x.get('hidden') or x.get('builtIn') is True \
                    or xkey.lower() in SYSTEM_TARGET_TYPES:
                continue
            result.append({'id': identifier, 'key': xkey, 'name': item_name(x) or xkey})
        try:
            collections = unwrap_list(local_get(self.port, f'/v1/spaces/{sid}/collections',
                                                timeout=15), 'collections')
        except (APIError, OSError, ValueError):
            collections = []
        return destination_rows(result, collections), []

    def collections(self, space_id):
        sid = urllib.parse.quote(space_id, safe='')
        rows = unwrap_list(local_get(self.port, f'/v1/spaces/{sid}/collections', timeout=8), 'collections')
        return sort_named([{'id': item_id(x), 'name': item_name(x)} for x in rows if item_id(x)
                and not x.get('hidden')
                and str(x.get('xKey') or x.get('x_key') or '').lower() not in ('collection', 'bin', 'miniapp')
                and item_name(x).lower() not in ('bin', 'miniapp', 'collection')])


def probe_anytwo(port: int) -> dict:
    """Distinguish unavailable ports, bootstrapping, authentication and valid API."""
    try:
        # A few preview builds expose /v1/spaces without /v1/health.
        health = None
        try:
            # A port probe answers once or not at all: no second chance here.
            health = local_get(port, '/v1/health', timeout=1.8, attempts=1)
        except APIError as exc:
            if exc.status not in (404, 405):
                raise
        if health is not None and (not isinstance(health, dict) or 'status' not in health):
            raise APIError('Unexpected /v1/health response (this port does not appear to be Anytwo).')
        spaces = Anytwo(port).spaces()
        return {'state': 'ok', 'detail': f'API connected on port {port} · {len(spaces)} visible space(s).',
                'port': port}
    except APIError as exc:
        return {'state': 'error', 'detail': f'Port {port} : {exc}'}


def windows_any_listening_ports() -> list[int]:
    """Windows-native fallback when psutil is not installed (no dependencies)."""
    if os.name != 'nt':
        return []
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        tasks = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True,
                               text=True, errors='replace', timeout=5,
                               creationflags=flags, check=True).stdout
        pids = {int(row[1]) for row in csv.reader(io.StringIO(tasks))
                if len(row) >= 2 and row[0].strip().lower() in
                ('any.exe', 'anytype-any.exe') and row[1].strip().isdigit()}
        if not pids:
            return []
        table = subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True,
                               text=True, errors='replace', timeout=5,
                               creationflags=flags, check=True).stdout
        ports = []
        for line in table.splitlines():
            fields = line.split()
            if len(fields) >= 5 and fields[0].upper() == 'TCP' and fields[-1].isdigit():
                hostport = fields[1].rsplit(':', 1)
                if len(hostport) == 2 and fields[-1] and int(fields[-1]) in pids \
                        and (fields[-2].upper() in ('LISTENING', 'LISTEN', 'ÉCOUTE', 'ECOUTE')
                             or fields[2].endswith(':0')):
                    try:
                        ports.append(int(hostport[1]))
                    except ValueError:
                        pass
        return ports
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def candidate_anytwo_ports(preferred: int | None = None) -> list[int]:
    candidates = [int(preferred)] if preferred else []
    # Current reported desktop port, documented SDK default, and older builds.
    candidates.extend([31310, 7001, 2657, 5344])
    try:
        import psutil
        pids = set()
        for process in psutil.process_iter(['pid', 'name']):
            name = str(process.info.get('name') or '').lower()
            if name in ('any.exe', 'any', 'anytype-any', 'any.app'):
                pids.add(process.info['pid'])
        if pids:
            for conn in psutil.net_connections(kind='inet'):
                if conn.pid in pids and conn.status == 'LISTEN' and conn.laddr:
                    candidates.append(conn.laddr.port)
    except Exception:
        pass
    candidates.extend(windows_any_listening_ports())
    return list(dict.fromkeys(p for p in candidates if 1 <= p <= 65535))


def discover_anytwo_port(preferred: int | None = None) -> int | None:
    """Check real Anytwo /v1 API; never mistake an arbitrary service for Anytwo."""
    for port in candidate_anytwo_ports(preferred):
        # TCP probe avoids multi-second HTTP timeouts on absent ports.
        try:
            with socket.create_connection(('127.0.0.1', port), timeout=0.25):
                pass
        except (OSError, TimeoutError):
            continue
        if probe_anytwo(port)['state'] == 'ok':
            return port
    return None

# --- Write operations used by the opt-in importer (never called by checks). ---

# A file served from the local device answers in well under a second. A
# transfer still silent after this many seconds is waiting for bytes that
# Anytype never downloaded: two 20-minute runs died there in December 2026.
FILE_DOWNLOAD_TIMEOUT = 15


def local_binary(port, path, *, method='GET', data=None, content_type=None,
                 headers=None, max_bytes=100 * 1024 * 1024, timeout=45):
    """Bounded binary transfer, loopback only, and no environment proxies."""
    check_io()
    req_headers = {'User-Agent': f'Any2Any/{VERSION}', **(headers or {})}
    if content_type:
        req_headers['Content-Type'] = content_type
    req = urllib.request.Request(f'http://127.0.0.1:{int(port)}{path}',
                                 data=data, method=method, headers=req_headers)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            length = resp.headers.get('Content-Length')
            if length and int(length) > max_bytes:
                raise APIError(f'File exceeds {max_bytes//1024//1024} MB (safety limit).')
            content = resp.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise APIError(f'File exceeds {max_bytes//1024//1024} MB (safety limit).')
            return content, resp.headers.get('Content-Type', 'application/octet-stream')
    except urllib.error.HTTPError as exc:
        raise APIError(f'HTTP {exc.code} for file: {exc.read(200).decode("utf8", "replace")}', exc.code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        if timed_out(exc):
            # A loopback transfer does not time out because the network is
            # slow: the payload is simply not on this device.
            raise observe_io_error(FileUnavailable(
                f'File not available locally: no answer in {timeout} s'), port) from exc
        raise observe_io_error(APIError(f'File upload failed: {exc}', not_sent=connection_refused(exc)), port) from exc


def anytype_property_definitions(api: Anytype, space_id: str) -> dict:
    """v2 property vocabulary; tolerate permission/version differences with warning at caller."""
    sid = urllib.parse.quote(space_id, safe='')
    rows = paginated(api.port, f'/v2/spaces/{sid}/properties', api.key)
    mapping = {}
    for prop in rows:
        if prop.get('format') in ('select','multi_select') and not prop.get('options'):
            identifier=prop.get('key') or prop.get('id')
            if identifier:
                try:
                    prop['options']=paginated(api.port, f'/v2/spaces/{sid}/properties/{_segment(identifier)}/options', api.key)
                except APIError:
                    prop['_options_unavailable']=True
        for name in (prop.get('key'), prop.get('name'), prop.get('id'), prop.get('internal_key')):
            if name:
                mapping[str(name).casefold()] = prop
    return mapping


def anytype_download(api: Anytype, space_id: str, file_id: str, *, timeout=FILE_DOWNLOAD_TIMEOUT):
    sid = urllib.parse.quote(space_id, safe='')
    fid = urllib.parse.quote(file_id, safe='')
    return local_binary(api.port, f'/v2/spaces/{sid}/files/{fid}/content',
                        headers={'Authorization': f'Bearer {api.key}'}, timeout=timeout)


def _segment(value):
    return urllib.parse.quote(str(value), safe='')


OWNER_PREFIX = 'type:'


def owner_path(owner):
    """Collection ou type : un propriétaire de propriétés, deux routes.

    Un identifiant de collection voyage nu, comme depuis toujours. Un
    propriétaire de type est préfixé « type: » par l'appelant, et c'est ce
    préfixe — jamais une heuristique sur la forme de l'identifiant — qui
    choisit la route. Les deux familles exposent les mêmes routes de
    propriétés côté Anytwo.
    """
    text = str(owner)
    if text.startswith(OWNER_PREFIX):
        return 'types', _segment(text[len(OWNER_PREFIX):])
    return 'collections', _segment(text)


def target_write(api: Anytwo, path, body, *, method='POST', timeout=25, retry_writes=False):
    """One write to the destination.

    `retry_writes` belongs to the caller: it states that sending the same
    request twice leaves the space in the same state, so a deadline without
    an answer may be asked again instead of costing the object.
    """
    return local_get(api.port, f'/v1{path}', method=method, body=body, timeout=timeout,
                     retry_writes=retry_writes)


def create_space(api: Anytwo, name):
    answer = target_write(api, '/spaces', {'name': name})
    sid = answer.get('id') or answer.get('spaceId')
    if not sid: raise APIError('Space creation: ID missing from the response.')
    return str(sid)


def create_collection(api: Anytwo, sid, name, xkey, icon=''):
    """A collection created by this import is born with its icon.

    `icon` is the destination's icon envelope, the one a type carries in
    `iconCid`. Measured against the destination: a collection stores that
    field and `any.icon` in the same place, so an emoji written afterwards
    simply replaces the glyph. A build that refuses the field must not
    cost the collection itself — it is then created exactly as before.
    """
    body = {'name': name, 'xKey': xkey}
    if icon:
        body['iconCid'] = str(icon)
    try:
        answer = target_write(api, f'/spaces/{_segment(sid)}/collections', body)
    except APIError as exc:
        if not icon or exc.status not in (400, 422):
            raise
        answer = target_write(api, f'/spaces/{_segment(sid)}/collections',
                              {'name': name, 'xKey': xkey})
    cid = answer.get('collectionId')
    if not cid: raise APIError('Collection creation: ID missing from the response.')
    return str(cid)


def create_object(api: Anytwo, sid, name, collections, emoji=None, icon_warnings=None,
                  type_key='page'):
    # The exact object-emoji field is client-version dependent. We only attempt
    # the intrinsic value (never put an icon in the content) and retry safely
    # when the engine rejects this optional field.
    base = {'type': str(type_key or 'page'), 'collections': list(dict.fromkeys(collections)),
            'initialProperties': {'any': {'name': name}}}

    def send(body):
        answer = target_write(api, f'/spaces/{_segment(sid)}/objects', body)
        oid = answer.get('objectId')
        if not oid:
            raise APIError('Object creation: ID missing from the response.')
        return str(oid)

    if emoji:
        candidate = json.loads(json.dumps(base))
        candidate['initialProperties']['any']['icon'] = emoji
        try:
            return send(candidate)
        except APIError as exc:
            if exc.status not in (400, 404, 422):
                raise
            if icon_warnings is not None:
                icon_warnings.append('Emoji icon not recognized by the Anytwo API; not added to the content')
    try:
        return send(base)
    except APIError as exc:
        # A destination that does not know the mirrored type must not cost the
        # object itself: it is created as a page and the report says so.
        if base['type'] == 'page' or exc.status not in (400, 404, 422):
            raise
        if icon_warnings is not None:
            icon_warnings.append('Type “' + base['type'] + '” rejected by Anytwo: object created as a page')
        return send({**base, 'type': 'page'})


def add_membership(api: Anytwo, sid, oid, cid):
    target_write(api, f'/spaces/{_segment(sid)}/properties/{_segment(oid)}/collections/{_segment(cid)}', None)


def list_columns(api: Anytwo, sid, cid):
    kind, owner = owner_path(cid)
    return unwrap_list(local_get(api.port, f'/v1/spaces/{_segment(sid)}/{kind}/{owner}/properties', timeout=12), 'properties')


def add_column(api: Anytwo, sid, cid, name, xkey, kind, fmt=None):
    payload = {'name': name, 'xKey': xkey, 'kind': kind}
    if fmt:
        payload['xFormat'] = fmt
        source_settings=json.loads((fmt.get('any2any') or {}).get('sourceSettings') or '{}')
        if source_settings.get('description'):payload['description']=source_settings['description']
    kind, owner = owner_path(cid)
    data = target_write(api, f'/spaces/{_segment(sid)}/{kind}/{owner}/properties', payload)
    pid = data.get('propId')
    if not pid: raise APIError('Property creation: ID missing from the response.')
    return str(pid)


def set_column_value(api: Anytwo, sid, oid, cid, prop_id, value):
    _, owner = owner_path(cid)
    # Setting one column to the same value twice is one outcome.
    target_write(api, f'/spaces/{_segment(sid)}/properties/{_segment(oid)}/set/{owner}',
                 {'patch': {prop_id: value}}, retry_writes=True)


def delete_column(api: Anytwo, sid, cid, prop_id):
    """Remove a column created by the importer (never a user-owned column)."""
    kind, owner = owner_path(cid)
    return target_write(api, f'/spaces/{_segment(sid)}/{kind}/{owner}/properties/{_segment(prop_id)}',
                        None, method='DELETE')


def set_markdown(api: Anytwo, sid, oid, content):
    # Replacing the whole body with the same markdown twice is one outcome.
    return target_write(api, f'/spaces/{_segment(sid)}/objects/{_segment(oid)}/editor/editor_blocks/markdown',
                        {'content': content}, method='PUT', timeout=35, retry_writes=True)


def append_markdown(api: Anytwo, sid, oid, content):
    if not content.strip(): return
    return target_write(api, f'/spaces/{_segment(sid)}/objects/{_segment(oid)}/editor/editor_blocks/markdown/append',
                        {'content': content}, method='POST', timeout=35)


def attach_file(api: Anytwo, sid, oid, name, content, mime):
    path = f'/v1/spaces/{_segment(sid)}/objects/{_segment(oid)}/files?name={_segment(name)}'
    data, _ = local_binary(api.port, path, method='POST', data=content,
                           content_type=mime, max_bytes=105 * 1024 * 1024)
    try:
        reply = json.loads(data.decode('utf8'))
    except (UnicodeError, ValueError) as exc:
        raise APIError('File attachment response is not JSON.') from exc
    fid = reply.get('id') or reply.get('fileId')
    if not fid: raise APIError('File uploaded but Anytwo identifier missing.')
    return str(fid)


def get_file_info(api: Anytwo, sid, fid):
    """Read back Anytwo's persisted file metadata after a CSV upload.

    Not all preview builds implement this route. Callers must treat an APIError
    here as a non-fatal, unavailable verification rather than a failed upload.
    """
    return local_get(api.port,
                     f'/v1/spaces/{_segment(sid)}/files/{_segment(fid)}', timeout=5)


def create_editor_block(api: Anytwo, sid: str, oid: str, kind: str, text: str,
                        style: dict | None = None, parent_id: str = '') -> str:
    """Add a native editor block, with open-ended style validated by the engine."""
    body = {'type': kind, 'text': text}
    if style:
        body['style'] = style
    if parent_id:
        body['nav'] = {'parentId': parent_id}
    result = target_write(api, f'/spaces/{_segment(sid)}/objects/{_segment(oid)}/editor/editor_blocks/blocks', body)
    ids = result.get('recordIds') or []
    if not ids:
        raise APIError('Block creation: no identifier returned.')
    return str(ids[0])
