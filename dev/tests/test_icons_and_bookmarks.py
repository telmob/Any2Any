"""Icons on collections and templates, and the URL of a native bookmark."""
import unittest
from unittest.mock import Mock, patch

import api_clients
import anytwo_backend
from api_clients import APIError, owner_path
from migration import Engine
from target_types import glyph_for, icon_cid


class CollectionIconTests(unittest.TestCase):
    def test_a_collection_is_created_with_its_icon(self):
        bodies = []

        def write(api, path, body, **kw):
            bodies.append(body)
            return {'collectionId': 'c1'}

        with patch('api_clients.target_write', side_effect=write):
            self.assertEqual(
                api_clients.create_collection(None, 'd', 'Notes', 'notes', icon='icon:v2:{}'), 'c1')
        self.assertEqual(bodies[0]['iconCid'], 'icon:v2:{}')
        self.assertEqual(bodies[0]['name'], 'Notes')

    def test_a_destination_that_refuses_the_icon_still_gets_its_collection(self):
        bodies = []

        def write(api, path, body, **kw):
            bodies.append(body)
            if 'iconCid' in body:
                raise APIError('icon refused', 400)
            return {'collectionId': 'c1'}

        with patch('api_clients.target_write', side_effect=write):
            self.assertEqual(
                api_clients.create_collection(None, 'd', 'Notes', 'notes', icon='icon:v2:{}'), 'c1')
        self.assertEqual(len(bodies), 2)
        self.assertNotIn('iconCid', bodies[1])

    def test_a_taken_handle_is_not_hidden_behind_an_icon_retry(self):
        def write(api, path, body, **kw):
            raise APIError('xkey_conflict', 409)

        with patch('api_clients.target_write', side_effect=write):
            with self.assertRaises(APIError):
                api_clients.create_collection(None, 'd', 'Notes', 'notes', icon='icon:v2:{}')


class EngineIconTests(unittest.TestCase):
    def engine(self, row=None, names=None, layouts=None):
        engine = Mock()
        engine.mirror_row.return_value = dict(row or {})
        engine.type_names = dict(names or {})
        engine.type_layouts = dict(layouts or {})
        engine.type_icon = lambda key, name='': Engine.type_icon(engine, key, name)
        return engine

    def test_a_type_collection_wears_the_glyph_of_its_type(self):
        engine = self.engine(row={'glyph': 'book'})
        self.assertEqual(Engine.collection_icon(engine, 'type:book', 'Livro'), icon_cid('book'))

    def test_an_adopted_type_without_a_recorded_glyph_still_hands_one_over(self):
        engine = self.engine(names={'task': 'Tarefa'}, layouts={'task': 'todo'})
        self.assertEqual(Engine.type_icon(engine, 'task'),
                         icon_cid(glyph_for('task', 'Tarefa', 'todo')))

    def test_a_collection_mirroring_the_source_keeps_the_library_glyph(self):
        engine = self.engine()
        self.assertEqual(Engine.collection_icon(engine, 'collection:c1', 'Zzz'),
                         icon_cid('library'))


class TemplateIconTests(unittest.TestCase):
    def bodies(self, refuse_icon=False, **kw):
        seen = []

        def write(api, path, body, **extra):
            seen.append(body)
            if refuse_icon and body['initialProperties']['any'].get('icon'):
                raise APIError('icon refused', 400)
            return {'objectId': 't1'}

        with patch('anytwo_backend.target_write', side_effect=write):
            created = anytwo_backend.create_template(None, 'd', 'Nota', [], **kw)
        return created, seen

    def test_a_minted_template_wears_the_glyph_of_its_type(self):
        created, seen = self.bodies(type_key='t-nota', icon='icon:v2:nota')
        self.assertEqual(created, 't1')
        self.assertEqual(seen[0]['type'], 't-nota')
        self.assertEqual(seen[0]['initialProperties']['any']['icon'], 'icon:v2:nota')
        self.assertIn('template', seen[0]['collections'])

    def test_the_emoji_of_the_source_template_wins_over_the_glyph(self):
        _, seen = self.bodies(type_key='t-nota', emoji='\U0001f4d2', icon='icon:v2:nota')
        self.assertEqual(seen[0]['initialProperties']['any']['icon'], '\U0001f4d2')

    def test_a_refused_icon_does_not_cost_the_template_nor_its_type(self):
        notes = []
        created, seen = self.bodies(refuse_icon=True, type_key='t-nota',
                                    icon='icon:v2:nota', issues=notes)
        self.assertEqual(created, 't1')
        self.assertEqual([body['type'] for body in seen], ['t-nota', 't-nota'])
        self.assertNotIn('icon', seen[1]['initialProperties']['any'])
        self.assertTrue(any('Icon not accepted' in note for note in notes))


class BookmarkUrlTests(unittest.TestCase):
    def engine(self):
        engine = Mock()
        engine._bookmark_url = None
        engine.dest_sid = 'd'
        engine.general_warnings = set()
        engine.bookmark_type.return_value = 't-bookmark'
        return engine

    def test_the_url_is_written_on_the_type_by_the_id_of_its_column(self):
        engine = self.engine()
        columns = [{'id': 'TNJ', 'xKey': 'archived'}, {'id': 'MJ4', 'xKey': 'url',
                                                       'name': 'Source URL'}]
        with patch('migration.list_columns', return_value=columns) as read:
            owner, prop = Engine.bookmark_url_property(engine)
        self.assertEqual((owner, prop), ('type:t-bookmark', 'MJ4'))
        read.assert_called_once_with(engine.target, 'd', 'type:t-bookmark')
        # The xKey is not a member of the object: the destination refused it.
        self.assertNotEqual(owner, 'bookmark')

    def test_a_bookmark_type_without_a_url_column_is_reported_once(self):
        engine = self.engine()
        with patch('migration.list_columns', return_value=[{'id': 'TNJ', 'xKey': 'archived'}]):
            self.assertEqual(Engine.bookmark_url_property(engine), ('type:t-bookmark', ''))
        self.assertTrue(any('URL column' in warning for warning in engine.general_warnings))

    def test_an_unreadable_type_is_a_warning_not_a_lost_import(self):
        engine = self.engine()
        with patch('migration.list_columns', side_effect=APIError('down', 500)):
            self.assertEqual(Engine.bookmark_url_property(engine), ('', ''))
        self.assertTrue(engine.general_warnings)


class RelationWidthTests(unittest.TestCase):
    def test_a_single_value_relation_is_relaxed_on_its_own_owner(self):
        engine = Mock()
        engine.dest_sid = 'd'
        with patch('migration.target_write') as write:
            Engine.relax_single_relation(engine, 'type:t-nota', 'p1')
        self.assertIn('/types/t-nota/properties/p1', write.call_args[0][1])
        self.assertEqual(write.call_args[0][2], {'set': {'xFormat.config.multiple': True}})
        self.assertEqual(write.call_args[1]['method'], 'PATCH')

    def test_an_option_of_a_type_column_never_travels_the_collections_route(self):
        self.assertEqual(owner_path('type:t-nota'), ('types', 't-nota'))
        self.assertEqual(owner_path('c1'), ('collections', 'c1'))


class BookmarkTitleUrlTests(unittest.TestCase):
    def test_a_url_kept_in_the_title_becomes_the_link(self):
        from migration import url_in_text
        self.assertEqual(url_in_text('"https://numpy.org/doc/stable/index.html"'),
                         'https://numpy.org/doc/stable/index.html')
        self.assertEqual(url_in_text(' http://example.com '), 'http://example.com')

    def test_a_real_title_is_not_read_as_a_link(self):
        from migration import url_in_text
        for name in ('Notes on numpy', 'https://a.example.com and more', '', None):
            self.assertIsNone(url_in_text(name))


class DressTests(unittest.TestCase):
    """An icon is added where there is none, and never over one."""

    def backend(self, record):
        reads = []
        writes = []

        def get(port, path, **kw):
            reads.append(path)
            return dict(record)

        def write(api, path, body, **kw):
            writes.append((path, body))
            record.update(body)
            return {}

        return get, write, reads, writes

    def test_a_type_without_an_icon_is_dressed(self):
        record = {'id': 't1', 'name': 'Profile'}
        get, write, reads, writes = self.backend(record)
        api = Mock(port=1)
        with patch('anytwo_backend.local_get', side_effect=get), \
             patch('anytwo_backend.target_write', side_effect=write):
            self.assertTrue(anytwo_backend.dress_type(api, 'd', 't1', icon_cid('user')))
        self.assertEqual(writes[0][1], {'iconCid': icon_cid('user')})

    def test_a_type_that_has_an_icon_keeps_it(self):
        record = {'id': 't1', 'iconCid': icon_cid('book')}
        get, write, reads, writes = self.backend(record)
        api = Mock(port=1)
        with patch('anytwo_backend.local_get', side_effect=get), \
             patch('anytwo_backend.target_write', side_effect=write):
            self.assertFalse(anytwo_backend.dress_type(api, 'd', 't1', icon_cid('user')))
        self.assertEqual(writes, [])

    def test_a_collection_without_an_icon_is_dressed(self):
        record = {'id': 'c1', 'name': 'People'}
        get, write, reads, writes = self.backend(record)
        api = Mock(port=1)
        with patch('anytwo_backend.local_get', side_effect=get), \
             patch('anytwo_backend.target_write', side_effect=write):
            self.assertTrue(anytwo_backend.dress_collection(api, 'd', 'c1', icon_cid('users')))
        self.assertEqual(writes[0][1], {'iconCid': icon_cid('users')})

    def test_an_empty_icon_writes_nothing(self):
        record = {'id': 'c1'}
        get, write, reads, writes = self.backend(record)
        api = Mock(port=1)
        with patch('anytwo_backend.local_get', side_effect=get), \
             patch('anytwo_backend.target_write', side_effect=write):
            self.assertFalse(anytwo_backend.dress_collection(api, 'd', 'c1', ''))
        self.assertEqual(writes, [])

    def test_the_mini_app_collections_have_their_own_glyph(self):
        from migration import APP_COLLECTION_GLYPHS
        self.assertEqual(APP_COLLECTION_GLYPHS['person'], 'users')
        self.assertEqual(APP_COLLECTION_GLYPHS['organization'], 'building')
        for glyph in APP_COLLECTION_GLYPHS.values():
            self.assertTrue(glyph and glyph == glyph.lower())


class AdoptedTypeTemplateTests(unittest.TestCase):
    """An adopted type is given a template only when it has none."""

    def templates(self, default):
        from anytype_templates import Templates
        engine = Mock()
        engine.target = Mock(port=1)
        engine.dest_sid = 'd'
        engine.mirror_handle = lambda key: 'profile'
        rows = Templates(engine)
        rows.engine = engine
        return rows, engine, default

    def test_an_adopted_type_without_a_default_template_wants_one(self):
        rows, engine, _ = self.templates('')
        with patch('anytype_templates.type_default_template', return_value=''):
            self.assertTrue(rows.adopted_without_template('contact', 'profile'))

    def test_an_adopted_type_that_already_opens_on_one_is_left_alone(self):
        rows, engine, _ = self.templates('tpl')
        with patch('anytype_templates.type_default_template', return_value='tpl'):
            self.assertFalse(rows.adopted_without_template('contact', 'profile'))

    def test_a_destination_that_refuses_the_read_adds_nothing(self):
        rows, engine, _ = self.templates('')
        with patch('anytype_templates.type_default_template',
                   side_effect=APIError('no', 500)):
            self.assertFalse(rows.adopted_without_template('contact', 'profile'))
        self.assertTrue(any('adopted type' in note for note in rows.warnings))


class AppCollectionIconTests(unittest.TestCase):
    """Every mini-app collection, not only the ones the import fills."""

    def engine(self, collections):
        engine = Engine.__new__(Engine)
        engine.plan = {}
        engine.target = Mock(port=1)
        engine.dest_sid = 'd'
        engine.general_warnings = set()
        engine.app_collections = collections
        return engine

    def test_a_collection_the_import_never_fills_is_dressed_too(self):
        # An import that recreates the source type Projeto files nothing in
        # Projects: the square stayed empty while People and Organisations,
        # which the import did fill, wore their glyph.
        engine = self.engine({'project': {'id': 'c-proj', 'name': 'Projects'},
                              'person': {'id': 'c-peo', 'name': 'People'}})
        seen = []
        with patch('migration.dress_collection',
                   side_effect=lambda api, sid, cid, icon: seen.append((cid, icon)) or True):
            dressed = Engine.dress_app_collections(engine)
        self.assertEqual(sorted(seen), [('c-peo', icon_cid('users')),
                                        ('c-proj', icon_cid('folder-kanban'))])
        self.assertEqual(sorted(dressed), ['People', 'Projects'])

    def test_an_absent_app_collection_is_skipped(self):
        engine = self.engine({})
        with patch('migration.dress_collection', side_effect=AssertionError):
            self.assertEqual(Engine.dress_app_collections(engine), [])

    def test_the_option_switches_the_whole_pass_off(self):
        engine = self.engine({'person': {'id': 'c-peo'}})
        engine.plan = {'collection_icons': False}
        with patch('migration.dress_collection', side_effect=AssertionError):
            self.assertEqual(Engine.dress_app_collections(engine), [])


if __name__ == '__main__':
    unittest.main()
