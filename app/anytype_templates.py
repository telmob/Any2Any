"""Read Anytype templates and attach native Anytwo templates to imported owners."""
from copy import deepcopy

from anytwo_backend import (APIError, add_membership, list_columns, set_column_value,
                            set_default_template, set_type_default_template,
                            type_default_template)
from source_views import source_value, MISSING
from target_types import decisions_from, effective_mode, normalize_word


def is_template(doc):
    return (doc.get('kind') in ('template', 'bundled_template')
            or doc.get('type') == 'template' or bool(doc.get('template_for')))

# A native Anytwo template only displays the properties that hold a saved
# value. Anytype templates carry two or three, so an imported template opens
# almost naked while its collection declares twenty columns.
BLANK_VALUES = {'string': '', 'boolean': False, 'array': []}
# Anytwo refuses an empty value for these formats instead of ignoring it.
UNSEEDABLE_FORMATS = {'url', 'email', 'phone', 'number', 'date', 'datetime'}
# A blank template is pointless for these: the native client never offers a
# creation button for a file, a collection or a system object.
UNTEMPLATED_TYPES = {'image', 'file', 'video', 'audio', 'pdf', 'collection', 'set',
                     'query', 'object_type', 'template', 'chat', 'participant',
                     'space', 'dashboard', 'date'}


def mirrored_type(engine, key, name=''):
    """xKey du type de destination, « page » si le miroir est indisponible."""
    resolve = getattr(engine, 'mirror_type', None)
    value = resolve(key, name) if callable(resolve) else 'page'
    return value if isinstance(value, str) and value else 'page'


def mirrored_icon(engine, key, name=''):
    """Icon envelope of the destination type, for the template it hosts."""
    resolve = getattr(engine, 'type_icon', None)
    value = resolve(key, name) if callable(resolve) else ''
    return value if isinstance(value, str) else ''


def mirrored_row(engine, key):
    """Row of the destination type: the name chosen, and whether it pre-existed."""
    resolve = getattr(engine, 'mirror_row', None)
    value = resolve(key) if callable(resolve) else {}
    return value if isinstance(value, dict) else {}


def mirrored_handle(engine, key):
    """Handle of the destination type, empty when no type was created."""
    resolve = getattr(engine, 'mirror_handle', None)
    value = resolve(key) if callable(resolve) else ''
    return value if isinstance(value, str) else ''


def blank_value(column):
    """Empty value that makes a property visible without inventing content."""
    form = column.get('xFormat') if isinstance(column.get('xFormat'), dict) else {}
    if str(form.get('type') or '') in UNSEEDABLE_FORMATS:
        return MISSING
    if column.get('kind') not in BLANK_VALUES:
        return MISSING
    return deepcopy(BLANK_VALUES[column['kind']])


class Templates:
    def __init__(self, engine):
        self.engine = engine
        self.rows = {}
        self.warnings = set()
        self.collection_templates = {}
        self.mirrored = set()
        self.seeded = []
        self.minted = []
        self.dropped = {}

    def write_value(self, *args):
        writer=getattr(type(self.engine),'resume_write_property',None)
        if writer:return writer(self.engine,set_column_value,*args)
        return set_column_value(*args)

    def type_key(self, value):
        value = str(value or '')
        aliases = {value, value.removeprefix('type-').removeprefix('ot-')}
        for typ in self.engine.inv['types']:
            if aliases.intersection({str(typ.get(k, '')) for k in ('id', 'key', 'name')}):
                return typ['key']
        return value

    def destination(self, key):
        """Identity of the destination type a source type lands on.

        Several source types can land on one destination type: Contato,
        Empresa and Humano all become the single Profile the Contacts app
        installs. Keyed by source type, the import minted one blank
        template each — three entries named “Profile” behind the creation
        button, where the destination has one type and wants one template.
        An empty answer means no destination type at all (a page).
        """
        engine = self.engine
        name = str(getattr(engine, 'type_names', {}).get(key) or key)
        handle = mirrored_handle(engine, key) or mirrored_type(engine, key, name)
        handle = str(handle or '').casefold()
        return handle if handle and handle != 'page' else ''

    def best_source(self, keys):
        """The source type that speaks for a destination shared by several.

        The one that IS the destination type wins — Humano on Profile, not
        Empresa — so the template, its name and its icon no longer depend on
        the order the objects happened to arrive in.
        """
        def rank(key):
            row = mirrored_row(self.engine, key)
            marks = {normalize_word(row.get('xkey') or ''), normalize_word(row.get('name') or '')}
            marks.discard('')
            name = normalize_word(getattr(self.engine, 'type_names', {}).get(key) or '')
            return (normalize_word(key) not in marks, name not in marks, str(key))

        return sorted(keys, key=rank)[0]

    def shared_groups(self, keys):
        """Source types grouped by the destination type they share."""
        groups = {}
        for key in sorted(keys):
            groups.setdefault(self.destination(key) or 'source:' + str(key), []).append(key)
        return groups

    def shared_note(self, keys, name):
        """Name the source types that had to share one template."""
        if len(keys) > 1:
            self.warnings.add('Source types ' + ', '.join('“' + str(k) + '”' for k in keys)
                              + ' share the destination type “' + str(name)
                              + '”: one template for all of them')

    def discover(self, entries, docs, reasons, collections=()):
        engine = self.engine
        used = {self.type_key(item.get('type')) for oid, item in entries.items()
                if not is_template(docs.get(oid, {}))}
        used.update(self.type_key(doc.get('template_for')) for doc in docs.values() if is_template(doc))
        required = set()
        for collection in collections:
            try:
                document = engine.source_views.document(collection['id'])
            except (APIError, ValueError, KeyError, TypeError):
                continue
            for block in document.get('blocks', []):
                if block.get('type') != 'dataview':
                    continue
                for view in block.get('views') or []:
                    if view.get('default_type_id'):
                        used.add(self.type_key(view['default_type_id']))
                    if view.get('default_template_id') and view['default_template_id'] not in ('blank', 'none'):
                        oid = view['default_template_id']
                        required.add(oid)
                        self.collection_templates.setdefault(oid, set()).add(collection['id'])
        read = getattr(engine.source, 'templates', None)
        rows = []
        if (used or required) and read is not None:
            try:
                rows = read(engine.sid)
            except APIError as exc:
                self.warnings.add('Source templates not read: '+str(exc))
        for oid, doc in list(docs.items()):
            if is_template(doc):
                self.rows[oid] = {'id':oid, 'template_for':self.type_key(doc.get('template_for'))}
        for row in rows:
            key = self.type_key(row.get('template_for'))
            if key not in used and row.get('id') not in self.rows and row.get('id') not in required:
                continue
            oid = row.get('id')
            if not oid:
                continue
            try:
                doc = docs.get(oid) or engine.source_views.document(oid)
            except (APIError, ValueError) as exc:
                self.warnings.add('Template source inaccessible : '+str(exc))
                continue
            self.rows[oid] = {**row, 'template_for':key}
            docs[oid] = doc
        self.keep_one_per_type(entries, reasons)
        # A dropped template leaves the documents too: every later pass walks
        # the documents and looks each one up among the entries. Left behind,
        # one dropped template stopped the import with a bare KeyError.
        for oid in self.dropped:
            docs.pop(oid, None)
        for oid, row in self.rows.items():
            doc = docs[oid]
            key = row['template_for']
            # The template is named after its type; the engine renames it to
            # the type as it is born in Anytwo once the mirror has run.
            names = getattr(engine, 'type_names', None)
            known = names.get(key) if isinstance(names, dict) else None
            name = str(known or (doc.get('properties') or {}).get('name') or row.get('name') or key)
            entries[oid] = {'id':oid, 'name':name, 'type':key}
            engine.names[oid] = name
            reasons.setdefault(oid, ['Template of source type “'+key+'”'])
        missing = required - self.rows.keys()
        if missing:
            self.warnings.add('Templates referenced by a view but unavailable: '+str(len(missing)))

    def keep_one_per_type(self, entries, reasons):
        """One template per type, and only for a type the import creates.

        Anytype lets a type carry several templates ("Template Anytype",
        variants…). Anytwo gets one: the source type's default template,
        otherwise the first by name, reproduced under the name of the type.
        A type adopted from the destination (Task, Bookmark, Profile…) keeps
        its own template, and a type imported as pages gets none. The views
        that pointed at a dropped template now point at the kept one.
        """
        engine = self.engine
        plan = getattr(engine, 'plan', None)
        target = plan.get('target') if isinstance(plan, dict) else None
        mappings = target.get('type_mappings') if isinstance(target, dict) else None
        decisions = decisions_from(mappings if isinstance(mappings, list) else [])
        inv = getattr(engine, 'inv', None)
        defaults = {}
        for typ in (inv.get('types', []) if isinstance(inv, dict) else []) or []:
            if not isinstance(typ, dict):
                continue
            for field in ('default_template_id', 'defaultTemplateId', 'default_template'):
                if typ.get(field):
                    defaults[str(typ.get('key'))] = str(typ[field])
                    break
        by_type = {}
        for oid, row in self.rows.items():
            by_type.setdefault(row['template_for'], []).append(oid)
        dropped = {}
        for key, oids in by_type.items():
            mode = effective_mode(key, decisions.get(key))
            keep = None
            if mode not in ('existing', 'page'):
                labels = engine.names if isinstance(getattr(engine, 'names', None), dict) else {}
                ranked = sorted(oids, key=lambda oid: (
                    oid != defaults.get(key), not self.rows[oid].get('default'),
                    str(labels.get(oid) or self.rows[oid].get('name') or '').casefold(), str(oid)))
                keep = ranked[0]
                self.rows[keep]['default'] = True
            for oid in oids:
                if oid != keep:
                    dropped[oid] = keep
        for oid, keep in dropped.items():
            self.rows.pop(oid, None)
            entries.pop(oid, None)
            reasons.pop(oid, None)
            scopes = self.collection_templates.pop(oid, None)
            if keep and scopes:
                self.collection_templates.setdefault(keep, set()).update(scopes)
        self.dropped = dropped
        if dropped:
            self.warnings.add(str(len(dropped)) + ' source template(s) not imported: one template '
                              'per created type, named after the type')

    def scopes(self, source_id, entries):
        engine = self.engine
        key = self.rows[source_id]['template_for']
        scopes = []
        for collection_source in sorted(self.collection_templates.get(source_id, set())):
            cid = engine.col_cache.get('collection:'+collection_source)
            if cid and cid not in scopes:
                scopes.append(cid)
        for oid, item in entries.items():
            if oid in self.rows or self.type_key(item.get('type')) != key:
                continue
            for cid in sorted(engine.memberships.get(oid, set())):
                if cid not in scopes:
                    scopes.append(cid)
        return scopes

    def mirror_values(self):
        """One source template can supply properties to several collections."""
        engine = self.engine
        for oid in self.rows:
            if isinstance(getattr(engine,'_skip',None),set) and oid in engine._skip:continue
            if oid not in engine.mapping:
                continue
            # A minted template has no result row: it comes from no source
            # object and carries no source property to mirror. Read by key,
            # it stopped the whole import with a bare KeyError.
            result = engine.results.get(oid)
            if result is None:
                continue
            for cid in engine.memberships.get(oid, set()):
                if cid == engine.property_owner.get(oid):
                    continue
                for saved in engine.written_properties.get(oid, {}).values():
                    try:
                        spec = saved.get('spec') or {}
                        identity = str(spec.get('internal_key') or spec.get('key') or spec.get('id') or '')
                        pid, form = engine.property(cid, saved['label'], saved['format'], None,
                            result['issues'], {}, override=(saved['kind'], deepcopy(saved['form'])),
                            source_key=identity or None)
                        value = deepcopy(saved['value'])
                        if saved['format'] in ('select', 'multi_select'):
                            keys = {opt['name']:key for key,opt in form.get('options', {}).items()}
                            value = [keys[saved['form']['options'][key]['name']] for key in value]
                        self.write_value(engine.target, engine.dest_sid, engine.mapping[oid], cid, pid, value)
                        self.mirrored.add((oid, cid, str(pid)))
                    except (APIError, KeyError, TypeError, ValueError) as exc:
                        result['errors'].append('Template property not reproduced: '+str(exc))

    def adopted_without_template(self, key, type_key):
        """True when an adopted type opens on no template at all.

        A type the destination already had keeps its own templates, and
        the import adds none next to them. Measured on the mini apps,
        though, Task, Bookmark and Profile arrive with none: the creation
        button then offers nothing, and a new object is born without the
        columns this import has just filled. Only that empty case is
        filled, and only once.
        """
        engine = self.engine
        handle = mirrored_handle(engine, key) or str(type_key or '')
        if not handle:
            return False
        try:
            return not type_default_template(engine.target, engine.dest_sid, handle)
        except (APIError, TypeError, ValueError, KeyError) as exc:
            self.warnings.add('Templates of the adopted type not read: ' + str(exc))
            return False

    def mint_missing(self, entries, docs):
        """Create a blank template for an imported type that has none.

        Anytype lets a type live without any template; Anytwo then offers no
        template at all behind the creation button of the collection, and a
        new object is born outside the directory and without its columns.
        The minted template is empty on purpose: it only carries the columns,
        which `seed_blank_properties` writes right after. One per destination
        type: source types that share a type share its template too.
        """
        engine = self.engine
        plan = getattr(engine, 'plan', None) or {}
        if not plan.get('blank_templates', True):
            return []
        from anytwo_backend import create_template
        covered = {row['template_for'] for row in self.rows.values()}
        occupied = {self.destination(key) for key in covered}
        occupied.discard('')
        wanted = {}
        for oid, item in entries.items():
            if oid in self.rows or oid not in engine.mapping: continue
            if oid in getattr(engine, 'collection_documents', {}): continue
            if is_template(docs.get(oid) or {}): continue
            key = self.type_key(item.get('type') or 'page')
            if key in covered or key in UNTEMPLATED_TYPES: continue
            scopes = wanted.setdefault(key, {})
            for cid in sorted(engine.memberships.get(oid, set())):
                if cid: scopes[cid] = True
        minted = []
        for group, keys in sorted(self.shared_groups(wanted).items()):
            if group in occupied:
                continue
            key = self.best_source(keys)
            scopes = wanted[key]
            row = mirrored_row(engine, key)
            # Le nom du template est celui du type tel qu'il naît dans Anytwo :
            # l'écran a pu le renommer, et un template au nom de la source
            # mentirait sur le bouton de création.
            name = str(row.get('name') or engine.type_names.get(key) or key)
            type_key = mirrored_type(engine, key, name)
            # Un type que l'espace avait déjà garde ses propres templates : on
            # n'en ajoute un que là où une collection en réclame un.
            # One template per type the import creates: an adopted type keeps
            # its own, and a type imported as pages gets none.
            if type_key == 'page':
                continue
            if row.get('adopted') and not self.adopted_without_template(key, type_key):
                continue
            # The chosen source type names the template: the choice does not
            # depend on order, so a resumed import finds the same one.
            source_id = 'any2any:blank-template:' + key
            notes = []
            try:
                target = engine.create_once(
                    'objects', source_id,
                    lambda: create_template(engine.target, engine.dest_sid, name, list(scopes),
                                            type_key=type_key, issues=notes,
                                            icon=mirrored_icon(engine, key, name)),
                    request=engine.page_creation_request(name, list(scopes), template=True,
                                                         type_key=type_key))
            except (APIError, TypeError, ValueError, KeyError) as exc:
                self.warnings.add('Blank template not created: ' + str(exc))
                continue
            self.warnings.update(notes)
            self.shared_note(keys, name)
            occupied.add(group)
            engine.mapping[source_id] = target
            engine.memberships[source_id] = set(scopes)
            self.rows[source_id] = {'id': source_id, 'template_for': key, 'minted': True,
                                    'shared_with': list(keys)}
            minted.append({'template_for': key, 'name': name, 'target_id': target,
                           'collections': list(scopes), 'shared_with': list(keys)})
        self.minted = list(self.minted) + minted
        return minted

    def mint_early(self, entries, docs):
        """Blank templates for mirrored types, before any object is created.

        Only a type the destination really has can host a template without a
        collection, so a type that falls back to a page waits for
        `mint_missing`, after the first pass, as before. The collections the
        template belongs to are added by `attach_scopes` once known. One
        template per destination type, whatever the number of source types
        that land on it.
        """
        engine = self.engine
        plan = getattr(engine, 'plan', None) or {}
        if not plan.get('blank_templates', True):
            return []
        from anytwo_backend import create_template
        covered = {row['template_for'] for row in self.rows.values()}
        occupied = {self.destination(key) for key in covered}
        occupied.discard('')
        wanted = set()
        for oid, item in entries.items():
            if oid in self.rows or oid in getattr(engine, 'collection_documents', {}):
                continue
            if is_template(docs.get(oid) or {}):
                continue
            key = self.type_key(item.get('type') or 'page')
            if key not in covered and key not in UNTEMPLATED_TYPES:
                wanted.add(key)
        minted = []
        for group, keys in sorted(self.shared_groups(wanted).items()):
            if group in occupied:
                continue
            key = self.best_source(keys)
            name = str(engine.type_names.get(key) or key)
            type_key = mirrored_type(engine, key, name)
            row = mirrored_row(engine, key)
            if type_key == 'page':
                continue
            if row.get('adopted') and not self.adopted_without_template(key, type_key):
                continue
            name = str(row.get('name') or name)
            source_id = 'any2any:blank-template:' + key
            notes = []
            try:
                target = engine.create_once(
                    'objects', source_id,
                    lambda: create_template(engine.target, engine.dest_sid, name, [],
                                            type_key=type_key, issues=notes,
                                            icon=mirrored_icon(engine, key, name)),
                    request=engine.page_creation_request(name, [], template=True,
                                                         type_key=type_key))
            except (APIError, TypeError, ValueError, KeyError) as exc:
                self.warnings.add('Blank template not created: ' + str(exc))
                continue
            self.warnings.update(notes)
            self.shared_note(keys, name)
            occupied.add(group)
            engine.mapping[source_id] = target
            engine.memberships[source_id] = set()
            self.rows[source_id] = {'id': source_id, 'template_for': key, 'minted': True,
                                    'early': True, 'shared_with': list(keys)}
            minted.append({'template_for': key, 'name': name, 'target_id': target,
                           'collections': [], 'shared_with': list(keys)})
        self.minted = list(self.minted) + minted
        return minted

    def type_defaults_early(self):
        """Make each mirrored type open on its template before objects exist."""
        engine = self.engine
        by_type = {}
        for oid, row in self.rows.items():
            if oid in engine.mapping:
                by_type.setdefault(row['template_for'], []).append(oid)
        for key, oids in sorted(by_type.items()):
            handle = mirrored_handle(engine, key)
            if not handle:
                continue
            chosen = [oid for oid in oids if self.rows[oid].get('default')] or oids
            if len(chosen) != 1:
                continue
            try:
                set_type_default_template(engine.target, engine.dest_sid, handle,
                                          engine.mapping[chosen[0]])
            except (APIError, TypeError, ValueError, KeyError) as exc:
                self.warnings.add('Default template of type "' + str(key)
                                  + '" not applied before the import: ' + str(exc))

    def template_of(self, key):
        """The destination template an object of this source type follows."""
        engine = self.engine
        oids = [oid for oid, row in self.rows.items()
                if row['template_for'] == key and oid in engine.mapping]
        if not oids:
            # Several source types can share one destination type: the
            # template of the group serves every one of them.
            group = self.destination(key)
            oids = [oid for oid, row in self.rows.items()
                    if group and oid in engine.mapping
                    and self.destination(row['template_for']) == group]
        chosen = [oid for oid in oids if self.rows[oid].get('default')] or oids
        return chosen[0] if len(chosen) == 1 else None

    def attach_scopes(self, entries):
        """File each template where the objects of its type were filed.

        Templates are created first, when no object has collections yet; the
        collections are known only after the first pass.
        """
        engine = self.engine
        for oid, row in self.rows.items():
            target = engine.mapping.get(oid)
            if not target:
                continue
            if row.get('minted'):
                wanted = []
                for other, item in entries.items():
                    if other in self.rows or self.type_key(item.get('type')) != row['template_for']:
                        continue
                    for cid in sorted(engine.memberships.get(other, set())):
                        if cid and cid not in wanted:
                            wanted.append(cid)
            else:
                wanted = self.scopes(oid, entries)
            owned = engine.memberships.setdefault(oid, set())
            for cid in wanted:
                if cid in owned:
                    continue
                try:
                    add_membership(engine.target, engine.dest_sid, target, cid)
                    owned.add(cid)
                except APIError as exc:
                    self.warnings.add('Template not filed in its collection: ' + str(exc))

    def seed_blank_properties(self):
        """Give an imported template every column of the collections it belongs to.

        Nothing is invented: the value written is the empty one for its kind,
        and a property that already holds a source value is never touched.
        Formats Anytwo refuses to leave empty are skipped, so a date or a
        number simply stays absent from the template.
        """
        engine = self.engine
        for oid in self.rows:
            if isinstance(getattr(engine, '_skip', None), set) and oid in engine._skip: continue
            target = engine.mapping.get(oid)
            if not target: continue
            written = set(engine.written_properties.get(oid, {}))
            # Le propriétaire des colonnes peut être le type lui-même : sans
            # lui, un template d'un type sans collection naîtrait pelé.
            owners = set(engine.memberships.get(oid, set()))
            owners.add(engine.property_owner.get(oid))
            for cid in sorted(owner for owner in owners if owner):
                if not cid: continue
                try:
                    columns = list_columns(engine.target, engine.dest_sid, cid)
                except (APIError, TypeError, ValueError, KeyError) as exc:
                    self.warnings.add('Template properties not completed: ' + str(exc))
                    continue
                for column in columns:
                    pid = str(column.get('id') or '')
                    if not pid or cid + '.' + pid in written or (oid, cid, pid) in self.mirrored:
                        continue
                    value = blank_value(column)
                    if value is MISSING: continue
                    try:
                        self.write_value(engine.target, engine.dest_sid, target, cid, pid, value)
                        self.seeded.append({'source_id': oid, 'collection_id': cid,
                                            'property_id': pid, 'name': column.get('name')})
                    except (APIError, TypeError, ValueError, KeyError) as exc:
                        self.warnings.add('Template property not initialized: ' + str(exc))
        return self.seeded

    def defaults(self, entries, docs):
        engine = self.engine
        choices = {}
        for oid, row in self.rows.items():
            if row.get('default'):
                for cid in engine.memberships.get(oid, set()):
                    choices.setdefault(cid, set()).add(oid)
        # A collection's active view takes precedence over the type-wide default.
        for source_id, doc in engine.collection_documents.items():
            cid = engine.col_cache.get('collection:'+source_id)
            for block in doc.get('blocks', []):
                if block.get('type') != 'dataview':
                    continue
                views = list(block.get('views') or [])
                active = block.get('active_view') or block.get('active_view_id')
                if active:
                    views.sort(key=lambda view:view.get('id') != active)
                if views and 'default_template_id' in views[0]:
                    selected = views[0]['default_template_id']
                    choices[cid] = {selected} if selected and selected not in ('blank', 'none') else set()
                configured = {v['default_template_id'] for v in views if v.get('default_template_id')}
                if len(configured) > 1:
                    self.warnings.add('Templates differ between views: only the active view\'s default is applied to the Anytwo collection')
        installed = []
        for cid, source_ids in choices.items():
            if not cid or not source_ids:
                continue
            if len(source_ids) != 1:
                self.warnings.add('Conflicting default templates in a destination collection: no arbitrary default applied')
                continue
            oid = next(iter(source_ids))
            result = engine.results.get(oid, {})
            if not result.get('target_id') or result.get('errors'):
                self.warnings.add('Default template not applied: template not fully imported')
                continue
            try:
                set_default_template(engine.target, engine.dest_sid, cid, engine.mapping[oid],
                    preserve_existing=cid in engine.existing_collections or
                        isinstance(getattr(engine,'resumed_collections',None),set) and cid in engine.resumed_collections)
                installed.append({'collection_id':cid, 'source_id':oid, 'target_id':engine.mapping[oid]})
            except APIError as exc:
                self.warnings.add('Default template not applied: '+str(exc))
        # Le bouton de création d'un type porte son propre défaut : sans lui,
        # un type miroir offre une page vide là où la source avait un template.
        type_defaults = []
        by_type = {}
        for oid, row in self.rows.items():
            if oid in engine.mapping:
                by_type.setdefault(row['template_for'], []).append(oid)
        for key, oids in sorted(by_type.items()):
            handle = mirrored_handle(engine, key)
            if not handle:
                continue
            chosen = [oid for oid in oids if self.rows[oid].get('default')] or oids
            if len(chosen) != 1:
                self.warnings.add('Competing templates for type “'+str(key)+'”: no default applied to the type')
                continue
            oid = chosen[0]
            result = engine.results.get(oid)
            if result is not None and (not result.get('target_id') or result.get('errors')):
                self.warnings.add('Default template of the type not applied: template not fully imported')
                continue
            try:
                set_type_default_template(engine.target, engine.dest_sid, handle, engine.mapping[oid])
                type_defaults.append({'type_key': key, 'handle': handle, 'source_id': oid,
                                      'target_id': engine.mapping[oid]})
            except (APIError, TypeError, ValueError, KeyError) as exc:
                self.warnings.add('Default template of type “'+str(key)+'” not applied: '+str(exc))
        # Keep the source-template lineage that the native client can display.
        for oid, doc in docs.items():
            if isinstance(getattr(engine,'_skip',None),set) and oid in engine._skip:continue
            if oid in self.rows or oid not in engine.mapping:
                continue
            ref = source_value(doc, 'source_object')
            refs = [] if ref is MISSING else (ref if isinstance(ref, list) else [ref])
            templates = [value for value in refs if value in self.rows and value in engine.mapping]
            if not templates:
                # No recorded lineage: the object follows its type's template,
                # the one the creation button would have used.
                fallback = self.template_of(self.type_key((entries.get(oid) or {}).get('type')))
                templates = [fallback] if fallback else []
            if len(templates) == 1:
                try:
                    self.write_value(engine.target, engine.dest_sid, engine.mapping[oid], 'any', 'template',
                                     {'id':engine.mapping[templates[0]], 'version':1})
                except APIError as exc:
                    self.warnings.add('Template reference not applied: '+str(exc))
        engine.report['templates'] = {'defaults':installed, 'type_defaults':type_defaults,
            'seeded':self.seeded, 'minted':self.minted, 'objects':[
            {'source_id':oid, 'target_id':engine.mapping.get(oid), 'template_for':row['template_for']}
            for oid,row in self.rows.items()]}
