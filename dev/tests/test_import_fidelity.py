"""Fidelity regressions proven by a real Anytype -> Anytwo migration.

Each case here reproduces something a full space migration got wrong in
December 2026 and had to be repaired by hand in the destination space.
"""
import ast
from pathlib import Path
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from anytwo_backend import add_account_favorites
from anytype_templates import Templates
from api_clients import (Anytype, APIError, FILE_OBJECT_TYPES, FileUnavailable,
                         clean_items, local_binary)
from logic import build_inventory, fidelity_notes
from rich_content import ImportedFile
from migration import (BIN_COLLECTION, BIN_NOTICE, TITLE_MAX, UNAVAILABLE_FILES_GIVE_UP,
                       Engine, lifted_title, plain_title, untitled,
                       bookmark_block_ref, bookmark_url, clean_template_hints,
                       discover_documents, icon_file_id, render_blocks,
                       replace_inline_links, select_scope)


class BookmarkBacklinkTests(unittest.TestCase):
    def test_imported_bookmark_block_links_its_object(self):
        """A bookmark block must point at the imported object, not at the web URL.

        Anytype draws the block from a bookmark object; linking the object keeps
        the card and, above all, the backlink to the page holding the block.
        """
        block = {'type': 'bookmark', 'object_id': 'src-bookmark',
                 'url': 'https://manteigaria.com/'}
        issues = set()
        text = render_blocks({'blocks': [block]}, {'src-bookmark': 'dst-bookmark'},
                             'space-1', {'src-bookmark': 'Pasteis de nata'},
                             False, lambda *_: None, issues)
        self.assertIn('[Pasteis de nata](any://o/space-1/dst-bookmark)', text)
        self.assertNotIn('https://manteigaria.com', text)
        self.assertNotIn('Bookmark enrichi non reproduit', issues)

    def test_bookmark_block_still_falls_back_to_the_web_url(self):
        """Object outside the import perimeter: the external link stays, flagged."""
        block = {'type': 'bookmark', 'object_id': 'src-bookmark',
                 'url': 'https://manteigaria.com/'}
        issues = set()
        text = render_blocks({'blocks': [block]}, {}, 'space-1',
                             {'src-bookmark': 'Pasteis de nata'},
                             False, lambda *_: None, issues)
        self.assertIn('[Pasteis de nata](https://manteigaria.com/)', text)
        self.assertIn('Bookmark enrichi non reproduit', issues)

    def test_bookmark_reference_is_read_from_every_known_shape(self):
        self.assertEqual(bookmark_block_ref({'object_id': 'a'}), 'a')
        self.assertEqual(bookmark_block_ref({'objectId': 'b'}), 'b')
        self.assertEqual(bookmark_block_ref({'targetObjectId': 'c'}), 'c')
        self.assertEqual(bookmark_block_ref({'bookmark': {'target_object_id': 'd'}}), 'd')
        self.assertIsNone(bookmark_block_ref({'type': 'bookmark',
                                              'url': 'https://example.com/item'}))


class TemplateSeedingTests(unittest.TestCase):
    """A native template only shows the properties that hold a saved value."""

    def engine(self):
        engine = Mock()
        engine.dest_sid = 'dest'
        engine.mapping = {'tpl': 'target-template'}
        engine.memberships = {'tpl': {'notes'}}
        engine.written_properties = {'tpl': {'notes.status': {'label': 'State'}}}
        engine._skip = set()
        return engine

    def columns(self):
        return [{'id': 'status', 'name': 'State', 'kind': 'array', 'xFormat': {'type': 'choice'}},
                {'id': 'tags', 'name': 'Tags', 'kind': 'array', 'xFormat': {'type': 'choice'}},
                {'id': 'people', 'name': 'People', 'kind': 'array', 'xFormat': {'type': 'relation'}},
                {'id': 'note', 'name': 'Note', 'kind': 'string', 'xFormat': {'type': 'longtext'}},
                {'id': 'done', 'name': 'Done', 'kind': 'boolean', 'xFormat': {'type': 'checkbox'}},
                {'id': 'due', 'name': 'Due', 'kind': 'datetime', 'xFormat': {'type': 'date'}},
                {'id': 'link', 'name': 'Link', 'kind': 'string', 'xFormat': {'type': 'url'}},
                {'id': 'price', 'name': 'Price', 'kind': 'number', 'xFormat': {'type': 'number'}}]

    def seed(self, engine, templates=None):
        templates = templates or Templates(engine)
        templates.rows = {'tpl': {'template_for': 'note'}}
        with patch('anytype_templates.list_columns', return_value=self.columns()), \
             patch('anytype_templates.set_column_value') as write:
            templates.seed_blank_properties()
        return templates, {call.args[4]: call.args[5] for call in write.call_args_list}

    def test_empty_values_are_written_for_the_columns_without_one(self):
        templates, written = self.seed(self.engine())
        self.assertEqual(written, {'tags': [], 'people': [], 'note': '', 'done': False})
        self.assertEqual({row['property_id'] for row in templates.seeded},
                         {'tags', 'people', 'note', 'done'})
        self.assertFalse(templates.warnings)

    def test_formats_the_server_refuses_empty_are_left_out(self):
        _, written = self.seed(self.engine())
        for refused in ('due', 'link', 'price'):
            self.assertNotIn(refused, written)

    def test_a_value_coming_from_the_source_is_never_overwritten(self):
        _, written = self.seed(self.engine())
        self.assertNotIn('status', written)

    def test_a_mirrored_value_is_never_overwritten(self):
        engine = self.engine()
        engine.memberships = {'tpl': {'notes', 'tasks'}}
        templates = Templates(engine)
        templates.mirrored.add(('tpl', 'tasks', 'tags'))
        _, written = self.seed(engine, templates)
        self.assertEqual(written['tags'], [])
        self.assertEqual(sum(1 for row in templates.seeded if row['property_id'] == 'tags'), 1)

    def test_a_resumed_template_is_not_written_again(self):
        engine = self.engine()
        engine._skip = {'tpl'}
        templates, written = self.seed(engine)
        self.assertEqual(written, {})


class BlankTemplateTests(unittest.TestCase):
    """A type without a source template left the creation button empty."""

    def engine(self):
        engine = Mock()
        engine.dest_sid = 'dest'
        engine.plan = {}
        engine.mapping = {'note-1': 'target-note'}
        engine.memberships = {'note-1': {'notes', 'archive'}}
        engine.collection_documents = {}
        engine.type_names = {'note': 'Nota'}
        engine.inv = {'types': [{'id': 'note', 'key': 'note', 'name': 'Nota'}]}
        engine.create_once = lambda kind, key, operation, request=None: operation()
        engine.page_creation_request = lambda *args, **kw: {}
        return engine

    def mint(self, engine, entries=None, docs=None):
        templates = Templates(engine)
        entries = entries if entries is not None else {'note-1': {'id': 'note-1', 'type': 'note'}}
        with patch('anytwo_backend.create_template', return_value='target-template') as create:
            minted = templates.mint_missing(entries, docs if docs is not None else {})
        return templates, minted, create

    def test_a_type_without_template_receives_a_blank_one_in_its_collections(self):
        engine = self.engine()
        templates, minted, create = self.mint(engine)
        self.assertEqual(create.call_args.args[2], 'Nota')
        self.assertEqual(create.call_args.args[3], ['archive', 'notes'])
        self.assertEqual(minted[0]['target_id'], 'target-template')
        self.assertEqual(engine.memberships['any2any:blank-template:note'], {'notes', 'archive'})
        self.assertEqual(templates.rows['any2any:blank-template:note']['template_for'], 'note')

    def test_a_type_that_already_has_a_source_template_is_left_alone(self):
        engine = self.engine()
        templates = Templates(engine)
        templates.rows = {'tpl': {'id': 'tpl', 'template_for': 'note'}}
        with patch('anytwo_backend.create_template') as create:
            minted = templates.mint_missing({'note-1': {'id': 'note-1', 'type': 'note'}}, {})
        create.assert_not_called()
        self.assertEqual(minted, [])

    def test_files_and_system_types_never_get_a_template(self):
        engine = self.engine()
        engine.memberships['picture'] = {'notes'}
        engine.mapping['picture'] = 'target-picture'
        _, minted, _ = self.mint(engine, entries={'picture': {'id': 'picture', 'type': 'image'}})
        self.assertEqual(minted, [])

    def test_a_minted_template_follows_the_name_the_type_is_born_with(self):
        # L'écran a pu renommer le type : un template au nom de la source
        # mentirait sur le bouton de création.
        engine = self.engine()
        engine.mirror_row = lambda key: {'id': 't-cible', 'name': 'Cible', 'adopted': False}
        _, minted, create = self.mint(engine)
        self.assertEqual(create.call_args.args[2], 'Cible')
        self.assertEqual(minted[0]['name'], 'Cible')

    def test_a_type_the_space_already_had_keeps_its_own_templates(self):
        engine = self.engine()
        engine.memberships = {'note-1': set()}
        engine.mirror_type = lambda key, name='', **kw: 't-task'
        engine.mirror_row = lambda key: {'id': 't-task', 'name': 'Task', 'adopted': True}
        _, minted, create = self.mint(engine)
        create.assert_not_called()
        self.assertEqual(minted, [])

    def test_the_option_can_be_turned_off(self):
        engine = self.engine()
        engine.plan = {'blank_templates': False}
        _, minted, create = self.mint(engine)
        create.assert_not_called()
        self.assertEqual(minted, [])


class UnavailableFileTests(unittest.TestCase):
    """Anytype holds the connection open for bytes it never downloaded."""

    def engine(self):
        engine = Engine.__new__(Engine)
        engine.source = object()
        engine.sid = 'src'
        engine.report = {}
        engine.unavailable_files = set()
        engine.files_degraded = False
        engine.general_warnings = set()
        return engine

    def test_a_timeout_is_a_missing_file_not_a_broken_api(self):
        with patch('urllib.request.build_opener', side_effect=socket.timeout()):
            with self.assertRaises(FileUnavailable) as raised:
                local_binary(31009, '/v2/spaces/s/files/f/content', timeout=15)
        self.assertIn('15', str(raised.exception))

    def test_the_file_is_named_in_the_report_and_the_import_goes_on(self):
        engine = self.engine()
        with patch('migration.anytype_download', side_effect=FileUnavailable('silence')):
            with self.assertRaises(FileUnavailable):
                engine.download_source_file('page', 'file-1', 'photo.png')
        self.assertEqual(engine.report['files_unavailable'],
                         [{'source_id': 'file-1', 'name': 'photo.png', 'object_id': 'page'}])
        self.assertFalse(engine.files_degraded)

    def test_the_run_stops_paying_the_timeout_once_the_source_gives_up(self):
        engine = self.engine()
        with patch('migration.anytype_download', side_effect=FileUnavailable('silence')) as download:
            for index in range(UNAVAILABLE_FILES_GIVE_UP):
                with self.assertRaises(FileUnavailable):
                    engine.download_source_file('page', 'file-%d' % index, 'photo.png')
            self.assertTrue(engine.files_degraded)
            with self.assertRaises(FileUnavailable):
                engine.download_source_file('page', 'late', 'late.png')
            self.assertEqual(download.call_count, UNAVAILABLE_FILES_GIVE_UP)
        self.assertTrue(engine.general_warnings)

    def test_a_successful_download_is_returned_untouched(self):
        engine = self.engine()
        with patch('migration.anytype_download', return_value=(b'bytes', 'image/png')):
            self.assertEqual(engine.download_source_file('page', 'file-1', 'photo.png'),
                             (b'bytes', 'image/png'))


class TemplateHintTests(unittest.TestCase):
    """Anytype template prompts are copied into every object created from it."""

    def test_an_instruction_paragraph_is_removed_whole(self):
        issues = set()
        blocks = clean_template_hints([
            {'type': 'paragraph', 'text': 'Insira novo conteúdo ou referencie existente (@)'},
            {'type': 'paragraph', 'text': 'Crie novas tarefas ou vincule existentes (@)'},
            {'type': 'paragraph', 'text': 'Texto real da nota.'}], issues)
        self.assertEqual(blocks, [{'type': 'paragraph', 'text': 'Texto real da nota.'}])
        self.assertIn('Ligne d’instruction de template Anytype retirée', issues)

    def test_a_heading_keeps_its_label_without_the_marker(self):
        issues = set()
        blocks = clean_template_hints([{'type': 'heading_3', 'text': '**Tarefas**: **(@)'}], issues)
        self.assertEqual(blocks, [{'type': 'heading_3', 'text': 'Tarefas'}])
        self.assertIn('Marqueur d’instruction de template Anytype retiré', issues)

    def test_ordinary_text_is_never_touched(self):
        issues = set()
        blocks = [{'type': 'paragraph', 'text': 'Escreva (@) para citar um objeto, depois continue.'},
                  {'type': 'code', 'text': 'print("(@)")'},
                  {'type': 'image', 'object_id': 'f'}]
        self.assertEqual(clean_template_hints(list(blocks), issues), blocks)
        self.assertFalse(issues)


class DeadLinkTests(unittest.TestCase):
    """An anytype:// address cannot be opened from the destination space."""

    def test_a_link_to_an_object_outside_the_import_keeps_only_its_words(self):
        issues = set()
        text = replace_inline_links('### [Arquivos](anytype://object?objectId=ot-file)',
                                    {}, 'dest', {}, issues)
        self.assertEqual(text, '### Arquivos')
        self.assertIn('Lien vers un objet non importé', issues)

    def test_a_mapped_link_still_becomes_the_destination_address(self):
        issues = set()
        text = replace_inline_links('[Label](anytype://object?objectId=source\\&spaceId=old)',
                                    {'source': 'target'}, 'dest', {}, issues)
        self.assertEqual(text, '[Label](any://o/dest/target)')
        self.assertFalse(issues)


class FidelityOptionsUiTests(unittest.TestCase):
    """The fidelity options are reachable from the import screen."""

    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]

    def read(self, name):
        return (self.root / name).read_text(encoding='utf-8')

    def test_both_options_are_offered_and_checked_by_default(self):
        html = self.read('app/static/index.html')
        for ident in ('hints-option', 'blank-templates-option', 'types-option',
                      'archive-option', 'favorites-option', 'orphan-files-option',
                      'native-bookmarks-option'):
            self.assertIn('id="%s" checked' % ident, html)

    def test_the_plan_carries_both_options(self):
        script = self.read('app/static/app.js')
        self.assertIn("clean_template_hints:$('hints-option')", script)
        self.assertIn("blank_templates:$('blank-templates-option')", script)
        # A screen without the checkbox keeps the engine default instead of false.
        self.assertIn("?!!$('hints-option').checked:true", script)
        self.assertIn("?!!$('blank-templates-option').checked:true", script)
        self.assertIn("mirror_types:$('types-option')", script)
        self.assertIn("?!!$('types-option').checked:true", script)
        self.assertIn("import_archived:$('archive-option')", script)
        self.assertIn("?!!$('archive-option').checked:true", script)
        self.assertIn("import_favorites:$('favorites-option')", script)
        self.assertIn("?!!$('favorites-option').checked:true", script)
        self.assertIn("orphan_files:$('orphan-files-option')", script)
        self.assertIn("?!!$('orphan-files-option').checked:true", script)
        self.assertIn("native_bookmarks:$('native-bookmarks-option')", script)
        self.assertIn("?!!$('native-bookmarks-option').checked:true", script)

    def test_the_labels_and_the_dry_run_lines_are_translated(self):
        catalog = self.read('app/static/i18n.js')
        html = self.read('app/static/index.html')
        for label in ('Nettoyer les restes de template',
                      'Créer un template vierge pour les types sans template',
                      'Recréer les types de la source dans Anytwo',
                      'Importer les objets archivés et la corbeille',
                      'Reprendre les favoris',
                      'Importer les fichiers sans objet',
                      'Importer les bookmarks en favoris natifs'):
            self.assertIn(label, html)
            self.assertIn('"%s": [' % label, catalog)
        for line in ('FIDÉLITÉ : restes de template conservés tels quels (option désactivée).',
                     'FIDÉLITÉ : aucun template vierge créé (option désactivée).',
                     'FIDÉLITÉ : types non recréés ; les objets naissent en page (option désactivée).',
                     'FIDÉLITÉ : objets archivés et corbeille laissés de côté (option désactivée).',
                     'Archivé à la source : placé dans la corbeille Anytwo',
                     'Dans la corbeille à la source : placé dans la corbeille Anytwo',
                     'FIDÉLITÉ : favoris de la source non repris (option désactivée).',
                     'Favoris de la source laissés de côté (option désactivée).',
                     'FIDÉLITÉ : fichiers sans objet laissés dans la source (option désactivée).',
                     'FIDÉLITÉ : bookmarks importés en page avec un lien titré (option désactivée).'):
            self.assertIn('"%s": [' % line, catalog)
        # A runtime value makes it a template entry, with its placeholder kept.
        self.assertIn('"Objet archivé non placé dans la corbeille : {}": [', catalog)

    def test_the_dry_run_announces_what_the_options_will_do(self):
        plan = {'clean_template_hints': False, 'blank_templates': True,
                'mirror_types': False, 'import_archived': False,
                'import_favorites': False}
        lines = [line for line in fidelity_notes(plan)]
        self.assertEqual(lines, [
            'FIDÉLITÉ : restes de template conservés tels quels (option désactivée).',
            'FIDÉLITÉ : un template vierge sera créé pour chaque type importé sans template source.',
            'FIDÉLITÉ : types non recréés ; les objets naissent en page (option désactivée).',
            'FIDÉLITÉ : objets archivés et corbeille laissés de côté (option désactivée).',
            'FIDÉLITÉ : favoris de la source non repris (option désactivée).',
            'FIDÉLITÉ : les bookmarks de la source deviendront des favoris natifs, '
            'avec leur URL et leur favicon, au lieu de pages portant un lien.'])

    def test_the_dry_run_announces_the_two_last_options_when_they_are_off(self):
        plan = {'files': True, 'orphan_files': False, 'native_bookmarks': False}
        lines = list(fidelity_notes(plan))
        self.assertIn('FIDÉLITÉ : bookmarks importés en page avec un lien titré (option désactivée).', lines)
        self.assertIn('FIDÉLITÉ : fichiers sans objet laissés dans la source (option désactivée).', lines)

    def test_the_orphan_line_is_silent_when_the_files_are_not_imported(self):
        # Nothing to say about files without an object when no file travels.
        lines = list(fidelity_notes({'files': False}))
        self.assertFalse([line for line in lines if 'fichiers' in line or 'Fichiers' in line])

    def test_the_dry_run_defaults_to_the_engine_behaviour(self):
        lines = list(fidelity_notes({}))
        self.assertTrue(lines[0].endswith('retirés des corps importés.'))
        self.assertIn('template vierge sera créé', lines[1])
        self.assertIn('types de la source seront recréés', lines[2])
        self.assertIn('importés dans la corbeille Anytwo', lines[3])
        self.assertIn('marqués favoris dans Anytwo', lines[4])
        self.assertIn('favoris natifs', lines[5])


class ArchivedAndBinTests(unittest.TestCase):
    """Anytype hides the archive and the bin from every list endpoint.

    Measured on the migrated space on 31 December 2026: 985 live objects,
    `archived == false` answers 985 too, and `archived == true` answers 3.
    The old reader dropped them twice over — the flags never even reached it.
    """

    def test_clean_items_tags_the_state_it_was_read_in(self):
        rows = clean_items([{'id': 'a', 'name': 'Note', 'type': 'note', 'archived': True}],
                           'archived')
        self.assertEqual([(r['id'], r['state']) for r in rows], [('a', 'archived')])

    def test_clean_items_without_a_state_still_drops_flagged_rows(self):
        rows = clean_items([{'id': 'a', 'archived': True},
                            {'id': 'b', 'is_deleted': True},
                            {'id': 'c', 'name': 'Live'}])
        self.assertEqual([r['id'] for r in rows], ['c'])
        self.assertEqual(rows[0]['state'], '')

    def test_hidden_objects_reads_one_pass_per_state(self):
        calls = []

        def fake(port, path, key, *, method='GET', body=None, max_pages=500):
            calls.append((path, method, body))
            prop = body['filters'][0]['property']
            return [{'id': 'arch-1', 'name': 'Archivée', 'type': 'note'}] if prop == 'archived' \
                else [{'id': 'bin-1', 'name': 'Jetée', 'type': 'note'}]

        with patch('api_clients.paginated', fake):
            rows = Anytype(31009, 'key').hidden_objects('space-1')
        self.assertEqual([(r['id'], r['state']) for r in rows],
                         [('arch-1', 'archived'), ('bin-1', 'bin')])
        self.assertEqual([c[1] for c in calls], ['POST', 'POST'])
        self.assertTrue(all(c[0].endswith('/v2/spaces/space-1/search') for c in calls))
        self.assertEqual([c[2]['filters'][0]['property'] for c in calls],
                         ['archived', 'is_deleted'])

    def test_a_source_that_refuses_the_filter_does_not_break_the_import(self):
        def fake(port, path, key, *, method='GET', body=None, max_pages=500):
            raise APIError('Filtre inconnu', status=400)

        with patch('api_clients.paginated', fake):
            self.assertEqual(Anytype(31009, 'key').hidden_objects('space-1'), [])

    def test_a_real_failure_is_still_raised(self):
        def fake(port, path, key, *, method='GET', body=None, max_pages=500):
            raise APIError('Anytype fermé', status=500)

        with patch('api_clients.paginated', fake):
            with self.assertRaises(APIError):
                Anytype(31009, 'key').hidden_objects('space-1')

    def test_objects_merges_the_hidden_passes_without_duplicating(self):
        api = Anytype(31009, 'key')
        live = [{'id': 'live-1', 'name': 'Vivante', 'type': 'note'}]
        with patch('api_clients.paginated', lambda *a, **k: live):
            with patch.object(Anytype, 'hidden_objects',
                              lambda self, sid: [{'id': 'live-1', 'name': 'Vivante',
                                                  'type': 'note', 'state': 'archived'},
                                                 {'id': 'arch-1', 'name': 'Archivée',
                                                  'type': 'note', 'state': 'archived'}]):
                self.assertEqual([r['id'] for r in api.objects('space-1')], ['live-1'])
                merged = api.objects('space-1', include_hidden=True)
        self.assertEqual([(r['id'], r.get('state')) for r in merged],
                         [('live-1', ''), ('arch-1', 'archived')])


class HiddenInventoryTests(unittest.TestCase):
    def inventory(self):
        api = Mock()
        api.objects.return_value = [
            {'id': 'live', 'name': 'Vivante', 'type': 'note', 'layout': 'note', 'state': '', 'raw': {}},
            {'id': 'arch', 'name': 'Archivée', 'type': 'note', 'layout': 'note',
             'state': 'archived', 'raw': {}},
            {'id': 'col', 'name': 'Collection archivée', 'type': 'collection',
             'layout': 'collection', 'state': 'archived', 'raw': {}}]
        api.types.return_value = [{'id': 'note', 'key': 'note', 'name': 'Note', 'layout': 'note'}]
        api.members.return_value = []
        return build_inventory(api, 'space-1', include_hidden=True), api

    def test_an_archived_collection_is_not_recreated_in_the_destination(self):
        inventory, _ = self.inventory()
        self.assertEqual([c['id'] for c in inventory['collections']], [])

    def test_the_counts_say_how_many_are_hidden(self):
        inventory, _ = self.inventory()
        self.assertEqual(inventory['stats']['archived'], 2)
        self.assertEqual(inventory['stats']['bin'], 0)

    def test_the_reader_is_asked_for_the_hidden_objects(self):
        _, api = self.inventory()
        api.objects.assert_called_once_with('space-1', include_hidden=True)

    def test_an_import_screen_that_predates_the_option_reads_only_the_live_ones(self):
        api = Mock()
        api.objects.return_value = []
        api.types.return_value = []
        build_inventory(api, 'space-1')
        api.objects.assert_called_once_with('space-1')


class HiddenSelectionTests(unittest.TestCase):
    def plan(self, **extra):
        return {'selection': {'kind': 'space'}, 'source_space': {'id': 's', 'name': 'Telmo'},
                'target': {'space_mode': 'create', 'space_name': 'Essai'}, **extra}

    def scope(self, **extra):
        inv = {'objects': [{'id': 'live', 'name': 'Vivante', 'state': ''},
                           {'id': 'arch', 'name': 'Archivée', 'state': 'archived'}],
               'collections': [], 'members': {}}
        roots, _, _ = select_scope(inv, self.plan(**extra))
        return [item['id'] for item in roots]

    def test_archived_objects_travel_by_default(self):
        self.assertEqual(sorted(self.scope()), ['arch', 'live'])

    def test_the_option_off_leaves_them_at_the_source(self):
        self.assertEqual(self.scope(import_archived=False), ['live'])

    def test_a_hidden_object_is_not_followed_when_the_option_is_off(self):
        views = Mock()
        views.document.return_value = {'blocks': [], 'properties': {}}
        views.items = {}
        selected = [{'id': 'arch', 'name': 'Archivée', 'type': 'note', 'state': 'archived'}]
        inv = {'all': selected}
        entries, docs, _ = discover_documents(Mock(), 's', inv, selected, {}, True,
                                             view_sources=views, keep_hidden=False)
        self.assertEqual(entries, {})
        self.assertEqual(docs, {})
        views.document.assert_not_called()


class BinFilingTests(unittest.TestCase):
    """The destination bin is a collection with a literal id."""

    def test_the_notice_names_the_state_the_object_came_in(self):
        self.assertEqual(BIN_COLLECTION, 'bin')
        self.assertIn('corbeille Anytwo', BIN_NOTICE['archived'])
        self.assertIn('corbeille Anytwo', BIN_NOTICE['bin'])
        self.assertIn('Archivé à la source', BIN_NOTICE['archived'])

if __name__ == '__main__':
    unittest.main()
class FavoritesTests(unittest.TestCase):
    """What the source starred is starred again, at the account level."""

    def test_the_source_is_asked_for_its_starred_objects_in_one_pass(self):
        api = Anytype(31009, 'key')
        with patch('api_clients.paginated', return_value=[{'id': 'a'}, {'id': 'b'}]) as read:
            self.assertEqual(api.starred('src'), ['a', 'b'])
        self.assertEqual(read.call_args.kwargs['body'],
                         {'filters': [{'property': 'starred', 'condition': 'equal', 'value': True}]})

    def test_a_source_without_the_property_does_not_break_the_import(self):
        api = Anytype(31009, 'key')
        with patch('api_clients.paginated', side_effect=APIError('Filtre inconnu', 400)):
            self.assertEqual(api.starred('src'), [])
        with patch('api_clients.paginated', side_effect=APIError('Anytype indisponible', 500)):
            with self.assertRaises(APIError):
                api.starred('src')

    def engine(self, starred, *, write=True):
        source = Mock()
        source.starred.return_value = starred
        engine = Engine(source, object(), {'all': [], 'types': [], 'members': {}},
                        {'source_space': {'id': 'src'}})
        engine.dest_sid = 'dest'
        engine.mapping = {'star': 'dst-star'}
        with patch('anytwo_backend.add_account_favorites', return_value=[{'status': 'created'}]) as star:
            result = engine.import_favorites({'star': {'name': 'PMP'}}, write=write)
        return engine, star, result

    def test_only_an_imported_object_is_starred_and_the_count_is_reported(self):
        engine, star, result = self.engine(['star', 'outside'])
        self.assertEqual(star.call_args.args[2],
                         [{'source_id': 'star', 'target_id': 'dst-star', 'name': 'PMP'}])
        self.assertEqual(engine.report['favorites_announced'], 2)
        self.assertEqual(result, [{'status': 'created'}])

    def test_the_option_off_counts_without_writing(self):
        engine, star, result = self.engine(['star'], write=False)
        star.assert_not_called()
        self.assertEqual(engine.report['favorites_announced'], 1)
        self.assertEqual(result, [])

    def test_a_source_that_cannot_be_read_is_a_warning_not_a_failure(self):
        source = Mock()
        source.starred.side_effect = APIError('Lecture refusée', 500)
        engine = Engine(source, object(), {'all': [], 'types': [], 'members': {}},
                        {'source_space': {'id': 'src'}})
        engine.dest_sid = 'dest'
        self.assertEqual(engine.import_favorites({}), [])
        self.assertTrue(any('Favoris de la source non lus' in warning
                            for warning in engine.general_warnings))

    def test_the_account_list_is_written_once_per_object_and_revives_a_removed_row(self):
        api = SimpleNamespace(port=31310)
        rows = {'any://o/dest/kept': {'id': 'any://o/dest/kept', 'pos': 'H!#,', 'removed': False},
                'any://o/dest/back': {'id': 'any://o/dest/back', 'pos': 'H!#-', 'removed': True}}

        def read(port, path, **kwargs):
            if path == '/v1/account':
                return {'techSpaceId': 'tech'}
            if '/bundles/' in path:
                self.assertIn('favorites', path)
                return {'bundle': {'rootId': 'root'}}
            if path.endswith('/parts'):
                return {'parts': [{'key': 'entries', 'datasets': [
                    {'key': 'entries', 'module': 'records', 'collection': 'favRecords'}]}]}
            self.assertEqual(kwargs['body']['dataset'], 'favRecords')
            return {'records': list(rows.values())}

        def write(target, path, body):
            self.assertEqual(path, '/spaces/tech/modify')
            for record in body['records']:
                rows[record['id']] = {'id': record['id'],
                                      **{op['path']: op['value'] for op in record['ops']}}
            return {}

        favorites = [{'target_id': 'kept', 'name': 'Kept'},
                     {'target_id': 'back', 'name': 'Back'},
                     {'target_id': 'new', 'name': 'New'}]
        with patch('anytwo_backend.local_get', side_effect=read), \
             patch('anytwo_backend.target_write', side_effect=write) as writes:
            statuses = [item['status'] for item in add_account_favorites(api, 'dest', favorites)]
        self.assertEqual(statuses, ['existing', 'created', 'created'])
        self.assertEqual(writes.call_count, 1)
        self.assertFalse(rows['any://o/dest/back']['removed'])
        self.assertEqual(rows['any://o/dest/new']['name'], 'New')
        self.assertEqual(rows['any://o/dest/new']['parentId'], '')
        self.assertLess(rows['any://o/dest/back']['pos'], rows['any://o/dest/new']['pos'])

    def test_a_rejected_favorite_is_raised_and_the_engine_turns_it_into_a_warning(self):
        api = SimpleNamespace(port=31310)

        def read(port, path, **kwargs):
            if path == '/v1/account':
                return {'techSpaceId': 'tech'}
            if '/bundles/' in path:
                return {'bundle': {'rootId': 'root'}}
            if path.endswith('/parts'):
                return {'parts': [{'key': 'entries', 'datasets': [
                    {'key': 'entries', 'module': 'records', 'collection': 'favRecords'}]}]}
            return {'records': []}

        with patch('anytwo_backend.local_get', side_effect=read), \
             patch('anytwo_backend.target_write', return_value={'rejections': ['any://o/dest/new']}):
            with self.assertRaises(APIError):
                add_account_favorites(api, 'dest', [{'target_id': 'new', 'name': 'New'}])


class OrphanFileTests(unittest.TestCase):
    """A file the source attaches to nothing still has to arrive.

    Measured on the migrated space on 31 December 2026: `GET /objects`
    answers 985 while the space holds 2130 images, 929 files, 245 videos
    and 1 audio. A file travels only because a block, a property, an icon
    or a cover names it, so the others never left the source.
    """

    def test_the_source_is_asked_for_every_file_type(self):
        api = Anytype(31009, 'key')
        with patch('api_clients.paginated', return_value=[{'id': 'f1', 'type': 'image'}]) as read:
            rows = api.file_objects('src')
        asked = [call.kwargs['body']['filters'][0] for call in read.call_args_list]
        self.assertEqual([filt['value'] for filt in asked], list(FILE_OBJECT_TYPES))
        self.assertEqual({filt['property'] for filt in asked}, {'type'})
        # The same file answered by two passes is read once.
        self.assertEqual([row['id'] for row in rows], ['f1'])

    def test_a_type_this_build_refuses_is_skipped_not_fatal(self):
        api = Anytype(31009, 'key')
        with patch('api_clients.paginated', side_effect=APIError('type inconnu', 400)):
            self.assertEqual(api.file_objects('src'), [])
        with patch('api_clients.paginated', side_effect=APIError('Anytype indisponible', 500)):
            with self.assertRaises(APIError):
                api.file_objects('src')

    def engine(self, rows, **plan):
        source = Mock()
        source.file_objects.return_value = rows
        engine = Engine(source, SimpleNamespace(port=31310),
                        {'all': [], 'types': [], 'members': {}},
                        {'source_space': {'id': 'src'}, 'files': True,
                         'selection': {'kind': 'space'}, **plan})
        engine.dest_sid = 'dest'
        return engine

    def sweep(self, engine, *, unavailable=()):
        def add_file(oid, fid, name, mime):
            if fid in unavailable:
                raise FileUnavailable('Fichier non disponible localement')
            return ImportedFile(f'any://f/dest/{fid}', name or fid, 'image/png')

        engine.add_file = add_file
        with patch('migration.create_object', return_value='dst-parking') as create, \
             patch('migration.set_markdown') as body, \
             patch('migration.append_markdown') as more:
            result = engine.import_orphan_files()
        return result, create, body, more

    def test_every_untravelled_file_is_parked_on_one_page(self):
        engine = self.engine([{'id': 'a', 'name': 'carnet.pdf', 'type': 'file'},
                              {'id': 'b', 'name': 'photo.png', 'type': 'image'}])
        engine.upload_cache[('dest', 'b')] = 'already there'
        result, create, body, more = self.sweep(engine)
        create.assert_called_once()
        self.assertEqual([row['source_id'] for row in result], ['a'])
        written = body.call_args.args[3]
        self.assertIn('[carnet.pdf](any://f/dest/a)', written)
        self.assertNotIn('photo.png', written)
        more.assert_not_called()
        self.assertEqual(engine.report['orphan_files_announced'], 2)
        self.assertEqual(engine.report['orphan_files_pending'], 1)
        self.assertEqual(engine.results['orphan-files']['status'], 'imported')

    def test_a_file_already_journaled_is_not_fetched_again(self):
        engine = self.engine([{'id': 'a', 'name': 'carnet.pdf', 'type': 'file'}])
        engine.journal = SimpleNamespace(get=lambda kind, key, default=None: {'target_id': 'old'})
        result, create, body, more = self.sweep(engine)
        self.assertEqual(result, [])
        create.assert_not_called()
        self.assertEqual(engine.report['orphan_files_pending'], 0)

    def test_the_option_off_counts_without_writing(self):
        engine = self.engine([{'id': 'a', 'name': 'carnet.pdf', 'type': 'file'}],
                             orphan_files=False)
        result, create, body, more = self.sweep(engine)
        self.assertEqual(result, [])
        create.assert_not_called()
        body.assert_not_called()
        self.assertEqual(engine.report['orphan_files_pending'], 1)

    def test_a_partial_selection_never_calls_a_file_orphaned(self):
        engine = self.engine([{'id': 'a', 'name': 'carnet.pdf', 'type': 'file'}],
                             selection={'kind': 'types', 'type_keys': ['note']})
        result, create, body, more = self.sweep(engine)
        self.assertEqual(result, [])
        engine.source.file_objects.assert_not_called()
        create.assert_not_called()

    def test_a_file_the_source_cannot_serve_is_an_issue_not_a_failure(self):
        engine = self.engine([{'id': 'a', 'name': 'carnet.pdf', 'type': 'file'},
                              {'id': 'b', 'name': 'photo.png', 'type': 'image'}])
        result, create, body, more = self.sweep(engine, unavailable={'a'})
        self.assertEqual([(row['source_id'], row['status']) for row in result],
                         [('a', 'error'), ('b', 'imported')])
        self.assertIn('[photo.png](any://f/dest/b)', body.call_args.args[3])
        self.assertTrue(any('Fichier sans objet non récupéré' in issue
                            for issue in engine.results['orphan-files']['issues']))
        self.assertEqual(engine.results['orphan-files']['status'], 'partial')

    def test_a_long_list_is_appended_in_chunks(self):
        rows = [{'id': f'f{index}', 'name': f'fichier-{index}.png', 'type': 'image'}
                for index in range(120)]
        engine = self.engine(rows)
        result, create, body, more = self.sweep(engine)
        self.assertEqual(len(result), 120)
        self.assertEqual(body.call_count, 1)
        self.assertEqual(more.call_count, 2)

    def test_the_source_reader_is_only_asked_when_files_are_imported(self):
        engine = self.engine([{'id': 'a', 'name': 'carnet.pdf', 'type': 'file'}], files=False)
        self.assertEqual(engine.import_orphan_files(), [])
        engine.source.file_objects.assert_not_called()


class NativeBookmarkTests(unittest.TestCase):
    """A source bookmark IS a bookmark, favicon included.

    Measured against a paired Anytype on 2026-12-31: a bookmark object
    carries its address in the `source` property and its favicon as an icon
    of format 'file' — the spelling the engine never read, which is why
    every imported bookmark arrived as a page with a bare link and no icon.
    """

    def test_a_favicon_icon_is_read_like_a_picture_icon(self):
        self.assertEqual(icon_file_id({'format': 'file', 'file': 'fav-1'}), 'fav-1')
        self.assertEqual(icon_file_id({'format': 'image', 'object_id': 'pic-1'}), 'pic-1')
        self.assertIsNone(icon_file_id({'format': 'emoji', 'emoji': '📘'}))
        self.assertIsNone(icon_file_id({'format': 'file'}))
        self.assertIsNone(icon_file_id('📘'))

    def test_the_address_is_read_from_the_source_property(self):
        self.assertEqual(bookmark_url({'properties': {
            'source': 'https://people.howstuffworks.com/x.htm'}}),
            'https://people.howstuffworks.com/x.htm')

    def engine(self, types, **plan):
        engine = Engine(Mock(), SimpleNamespace(port=31310),
                        {'all': [], 'types': [], 'members': {}},
                        {'source_space': {'id': 'src'}, **plan})
        engine.dest_sid = 'dest'
        engine.types = SimpleNamespace(existing=lambda: types, _existing=types)
        return engine

    def test_an_existing_bookmark_type_is_used_as_is(self):
        engine = self.engine({'xkey:bookmark': {'id': 'type-bookmark'}})
        with patch('migration.target_write') as setup:
            self.assertEqual(engine.bookmark_type(), 'bookmark')
        setup.assert_not_called()

    def test_a_space_without_the_module_is_asked_to_install_it_once(self):
        state = {'types': {}}

        def install(target, path, body):
            self.assertEqual(path, '/catalog/bookmarks/setup')
            self.assertEqual(body, {'spaceId': 'dest'})
            state['types'] = {'xkey:bookmark': {'id': 'type-bookmark'}}
            return {'bundles': []}

        engine = self.engine({})
        engine.types = SimpleNamespace(existing=lambda: state['types'], _existing=None)
        with patch('migration.target_write', side_effect=install) as setup:
            self.assertEqual(engine.bookmark_type(), 'bookmark')
            self.assertEqual(engine.bookmark_type(), 'bookmark')
        self.assertEqual(setup.call_count, 1)

    def test_a_destination_that_refuses_keeps_the_titled_link(self):
        engine = self.engine({})
        with patch('migration.target_write', side_effect=APIError('Module inconnu', 404)):
            self.assertIsNone(engine.bookmark_type())
        self.assertTrue(any('Module Favoris non installé' in warning
                            for warning in engine.general_warnings))
        # The answer is remembered: one refusal, not one per bookmark.
        with patch('migration.target_write') as setup:
            self.assertIsNone(engine.bookmark_type())
        setup.assert_not_called()

    def test_the_option_off_never_touches_the_destination(self):
        engine = self.engine({'xkey:bookmark': {'id': 'type-bookmark'}}, native_bookmarks=False)
        with patch('migration.target_write') as setup:
            self.assertIsNone(engine.bookmark_type())
        setup.assert_not_called()


class FidelityTranslationTests(unittest.TestCase):
    """Every diagnostic of these fixes must answer in English and German.

    `test_translation_coverage` walks the French strings of `app/*.py` and
    demands a catalogue entry for each: a fix that ships a new diagnostic
    without its two translations breaks the whole suite, not only itself.
    """

    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]
        self.catalog = (self.root / 'app/static/i18n.js').read_text(encoding='utf-8')

    def test_the_plain_diagnostics_are_in_the_catalogue(self):
        for line in ('Colonnes portées par le type indisponibles : les propriétés restent sur la collection',
                      'Création du type : identifiant absent de la réponse.',
                      'Création du type impossible.',
                      'Le contrat local n’annonce pas la création de types',
                      'Le template par défaut du type n’a pas pu être confirmé.',
                      'Miroir de types désactivé : les objets naissent en page.',
                      'Template par défaut du type non appliqué : template non importé complètement',
                      'Type Favori indisponible : favoris importés en page',
                      'Fichiers de la source sans objet importé',
                      'Fichiers sans objet laissés dans la source (option désactivée).',
                      'FIDÉLITÉ : les fichiers que la source ne rattache à aucun objet seront importés et rassemblés sur une page de l’espace cible.',
                      'FIDÉLITÉ : fichiers sans objet laissés dans la source (option désactivée).',
                      'FIDÉLITÉ : les bookmarks de la source deviendront des favoris natifs, avec leur URL et leur favicon, au lieu de pages portant un lien.',
                      'FIDÉLITÉ : bookmarks importés en page avec un lien titré (option désactivée).'):
            self.assertIn('"%s": [' % line, self.catalog)

    def test_the_diagnostics_carrying_a_value_keep_their_placeholder(self):
        for line in ('Fichier non disponible localement : aucune réponse en {} s',
                      'Fichier sans objet non récupéré : {}',
                      'Fichiers sans objet : {}/{}…',
                      'Fichiers sans objet : {} importé(s), {} indisponible(s).',
                      'Fichiers sans objet non listés : {}',
                      'Page des fichiers sans objet non créée : {}',
                      'Liste des fichiers sans objet : {}',
                      'Module Favoris non installé dans l’espace cible : {}',
                      'URL du favori non écrite : {}',
                      'Types de l’espace cible non lus : {}',
                      'Type « {} » non créé dans Anytwo : {}',
                      'Type « {} » refusé par Anytwo : objet créé en page',
                      'Types Anytwo : {} créé(s), {} réutilisé(s).',
                      'Template par défaut du type « {} » non appliqué : {}',
                      'Templates concurrents pour le type « {} » : aucun défaut appliqué au type',
                      'Template vierge non créé : {}',
                      'Propriétés du template non complétées : {}'):
            self.assertIn('"%s": [' % line, self.catalog)

    def test_a_one_line_docstring_of_these_modules_is_written_in_english(self):
        # A French one-line docstring is collected as a message by the coverage
        # test: the modules of the type mirror answer in English instead.
        for name in ('target_types.py', 'target_contract.py'):
            tree = ast.parse((self.root / 'app' / name).read_text(encoding='utf-8'))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)):
                    continue
                text = ast.get_docstring(node, clean=False) or ''
                if '\n' in text:
                    continue
                self.assertFalse(set(text) & set('éèêëàâîïôùûçœÉÀ'), name + ': ' + text)


class WindowsLauncherTests(unittest.TestCase):
    """A plain checkout of this branch has to start and be testable on Windows."""

    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]

    def test_every_application_module_travels_in_the_source_archive(self):
        # The type mirror added two modules the distribution allowlist never
        # learned: a packaged copy would start and crash on the first import.
        from tools.build_release import APP_FILES
        modules = sorted(path.name for path in (self.root / 'app').glob('*.py'))
        self.assertEqual([name for name in modules if name not in APP_FILES], [])

    def test_the_windows_launcher_checks_the_python_it_found(self):
        script = (self.root / 'demarrer.bat').read_text(encoding='utf-8')
        self.assertIn('--profile unified', script)
        self.assertIn('sys.version_info >= (3, 10)', script)
        for label in (':nopython', ':oldpython'):
            self.assertIn(label, script)
        # A .bat is read in the active code page: its messages stay accent-free.
        self.assertTrue(script.isascii())

    def test_the_windows_test_launcher_runs_the_whole_suite(self):
        script = (self.root / 'dev/tools/development/tester.bat').read_text(encoding='utf-8')
        self.assertIn('dev\\run_tests.py', script)


class LiftedTitleTests(unittest.TestCase):
    """An Anytype Note carries no name: its first block IS the title.

    Imported untouched, 141 objects of the January 2027 test import landed
    as "(Sans titre)" with the title repeated as the first line of the body.
    """

    def lift(self, blocks, name='(Sans titre)', properties=None):
        engine = SimpleNamespace(names={}, results={}, report={})
        entries = {'o1': {'id': 'o1', 'name': name, 'type': 'note'}}
        docs = {'o1': {'properties': properties or {}, 'blocks': blocks}}
        lifted = Engine.lift_titles(engine, entries, docs)
        return engine, entries['o1'], docs['o1'], lifted

    def test_the_first_paragraph_becomes_the_name_and_leaves_the_body(self):
        engine, entry, doc, lifted = self.lift(
            [{'type': 'paragraph', 'text': 'Garmin discount code 20%'},
             {'type': 'paragraph', 'text': 'Valid until March'}])
        self.assertEqual(entry['name'], 'Garmin discount code 20%')
        self.assertEqual([block['text'] for block in doc['blocks']], ['Valid until March'])
        self.assertEqual(engine.names['o1'], 'Garmin discount code 20%')
        self.assertEqual(lifted, [{'source_id': 'o1', 'name': 'Garmin discount code 20%'}])
        self.assertEqual(engine.report['lifted_titles'], lifted)

    def test_a_heading_is_lifted_the_same_way(self):
        _, entry, doc, _ = self.lift([{'type': 'heading_1', 'text': 'Mapping BATNA'}])
        self.assertEqual(entry['name'], 'Mapping BATNA')
        self.assertEqual(doc['blocks'], [])

    def test_a_blank_opening_paragraph_is_spacing_and_is_kept(self):
        _, entry, doc, _ = self.lift([{'type': 'paragraph', 'text': ''},
                                      {'type': 'paragraph', 'text': 'Titre'}])
        self.assertEqual(entry['name'], 'Titre')
        self.assertEqual([block['text'] for block in doc['blocks']], [''])

    def test_markup_and_link_syntax_never_reach_the_name(self):
        self.assertEqual(plain_title('**Dune** et `Messiah`'), 'Dune et Messiah')
        self.assertEqual(plain_title('[Pasteis](any://o/s/o1) de nata'), 'Pasteis de nata')
        self.assertEqual(plain_title('  ligne\n   coupee '), 'ligne coupee')

    def test_a_name_given_by_the_source_is_never_touched(self):
        _, entry, doc, lifted = self.lift([{'type': 'paragraph', 'text': 'Premier bloc'}],
                                          name='Note de Telmo')
        self.assertEqual((entry['name'], lifted), ('Note de Telmo', []))
        self.assertEqual(len(doc['blocks']), 1)

    def test_a_name_held_by_the_document_wins_over_the_list_placeholder(self):
        _, entry, doc, lifted = self.lift([{'type': 'paragraph', 'text': 'Premier bloc'}],
                                          properties={'name': 'Vrai nom'})
        self.assertEqual((entry['name'], lifted), ('(Sans titre)', []))
        self.assertEqual(len(doc['blocks']), 1)

    def test_a_paragraph_too_long_to_be_a_name_stays_in_the_body(self):
        long_text = 'x' * (TITLE_MAX + 1)
        _, entry, doc, lifted = self.lift([{'type': 'paragraph', 'text': long_text}])
        self.assertEqual((entry['name'], lifted), ('(Sans titre)', []))
        self.assertEqual(doc['blocks'][0]['text'], long_text)

    def test_a_body_opening_on_anything_else_is_left_alone(self):
        for block in ({'type': 'image', 'object_id': 'f1'},
                      {'type': 'table', 'rows': []},
                      {'type': 'paragraph', 'text': 'Indente', 'indent': 1}):
            _, entry, doc, lifted = self.lift([block, {'type': 'paragraph', 'text': 'Titre'}])
            self.assertEqual((entry['name'], lifted), ('(Sans titre)', []), block['type'])
            self.assertEqual(len(doc['blocks']), 2)

    def test_the_placeholder_is_recognised_in_every_language_the_source_answers(self):
        for placeholder in ('', '  ', '(Sans titre)', 'Sans titre', 'Untitled',
                            '(Untitled)', 'Ohne Titel', '(Sem Título)'):
            self.assertTrue(untitled(placeholder), placeholder)
        for real in ('Note', 'Sans titre de propriete', '(Sans titre) 2'):
            self.assertFalse(untitled(real), real)
