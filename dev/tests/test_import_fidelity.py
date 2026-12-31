"""Fidelity regressions proven by a real Anytype -> Anytwo migration.

Each case here reproduces something a full space migration got wrong in
December 2026 and had to be repaired by hand in the destination space.
"""
from pathlib import Path
import socket
import unittest
from unittest.mock import Mock, patch

from anytype_templates import Templates
from api_clients import FileUnavailable, local_binary
from logic import fidelity_notes
from migration import (UNAVAILABLE_FILES_GIVE_UP, Engine, bookmark_block_ref,
                       clean_template_hints, render_blocks, replace_inline_links)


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
    """The two fidelity options are reachable from the import screen."""

    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]

    def read(self, name):
        return (self.root / name).read_text(encoding='utf-8')

    def test_both_options_are_offered_and_checked_by_default(self):
        html = self.read('app/static/index.html')
        for ident in ('hints-option', 'blank-templates-option', 'types-option'):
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

    def test_the_labels_and_the_dry_run_lines_are_translated(self):
        catalog = self.read('app/static/i18n.js')
        html = self.read('app/static/index.html')
        for label in ('Nettoyer les restes de template',
                      'Créer un template vierge pour les types sans template',
                      'Recréer les types de la source dans Anytwo'):
            self.assertIn(label, html)
            self.assertIn('"%s": [' % label, catalog)
        for line in ('FIDÉLITÉ : restes de template conservés tels quels (option désactivée).',
                     'FIDÉLITÉ : aucun template vierge créé (option désactivée).',
                     'FIDÉLITÉ : types non recréés ; les objets naissent en page (option désactivée).'):
            self.assertIn('"%s": [' % line, catalog)

    def test_the_dry_run_announces_what_the_options_will_do(self):
        plan = {'clean_template_hints': False, 'blank_templates': True, 'mirror_types': False}
        lines = [line for line in fidelity_notes(plan)]
        self.assertEqual(lines, [
            'FIDÉLITÉ : restes de template conservés tels quels (option désactivée).',
            'FIDÉLITÉ : un template vierge sera créé pour chaque type importé sans template source.',
            'FIDÉLITÉ : types non recréés ; les objets naissent en page (option désactivée).'])

    def test_the_dry_run_defaults_to_the_engine_behaviour(self):
        lines = list(fidelity_notes({}))
        self.assertTrue(lines[0].endswith('retirés des corps importés.'))
        self.assertIn('template vierge sera créé', lines[1])
        self.assertIn('types de la source seront recréés', lines[2])

if __name__ == '__main__':
    unittest.main()
