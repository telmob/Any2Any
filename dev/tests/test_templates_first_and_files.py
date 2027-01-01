"""Templates before objects, and files back in the objects that own them."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from anytype_templates import Templates
from migration import Engine, block_file_id


class FakeEngine:
    def __init__(self):
        self.plan = {}
        self.inv = {'types': [{'key': 'tarefa', 'id': 't1', 'name': 'Tarefa'},
                              {'key': 'objetivo', 'id': 't2', 'name': 'Objetivo'}]}
        self.type_names = {'tarefa': 'Tarefa', 'objetivo': 'Objetivo'}
        self.mapping = {}
        self.memberships = {}
        self.collection_documents = {}
        self.target = object(); self.dest_sid = 'd1'

    def mirror_type(self, key, name=''):
        return 'type-' + key

    def mirror_row(self, key):
        return {'name': self.type_names[key]}

    def mirror_handle(self, key):
        return 'h-' + key

    def create_once(self, kind, key, operation, request=None):
        return operation()

    def page_creation_request(self, *args, **kwargs):
        return {}


class EarlyTemplatesTests(unittest.TestCase):
    def test_each_type_gets_its_own_blank_template_before_objects(self):
        engine = FakeEngine(); templates = Templates(engine)
        entries = {'a': {'type': 'tarefa'}, 'b': {'type': 'objetivo'}}
        made = []
        def create(api, sid, name, cols, type_key='page', issues=None, emoji=None):
            made.append((name, type_key)); return 'tpl-' + name
        with patch('anytwo_backend.create_template', side_effect=create):
            minted = templates.mint_early(entries, {})
        self.assertEqual(sorted(made), [('Objetivo', 'type-objetivo'), ('Tarefa', 'type-tarefa')])
        self.assertEqual(len(minted), 2)
        self.assertEqual(templates.template_of('tarefa'), 'any2any:blank-template:tarefa')

    def test_template_is_filed_where_its_objects_were(self):
        engine = FakeEngine(); templates = Templates(engine)
        templates.rows['any2any:blank-template:tarefa'] = {'template_for': 'tarefa', 'minted': True}
        engine.mapping['any2any:blank-template:tarefa'] = 'tpl'
        engine.memberships = {'a': {'c1'}}
        added = []
        with patch('anytype_templates.add_membership', side_effect=lambda *a: added.append(a[-1])):
            templates.attach_scopes({'a': {'type': 'tarefa'}})
        self.assertEqual(added, ['c1'])


class DroppedTemplatesTests(unittest.TestCase):
    def test_a_dropped_template_leaves_the_documents_too(self):
        # One template per type: the second one is dropped from the entries
        # AND from the documents. Left in the documents, it stopped the whole
        # import with a bare KeyError on its id (the 0.12.2 log).
        engine = FakeEngine(); engine.sid = 's'; engine.names = {}
        engine.source = SimpleNamespace(templates=lambda sid: [])
        engine.source_views = SimpleNamespace(document=lambda oid: {})
        templates = Templates(engine)
        entries = {'a': {'type': 'tarefa'}, 't1': {'type': 'template'}, 't2': {'type': 'template'}}
        docs = {'a': {},
                't1': {'kind': 'template', 'template_for': 'tarefa', 'properties': {'name': 'Tarefa A'}},
                't2': {'kind': 'template', 'template_for': 'tarefa', 'properties': {'name': 'Tarefa B'}}}
        templates.discover(entries, docs, {})
        self.assertEqual(len(templates.rows), 1)
        self.assertEqual(set(docs), set(entries))


class FileBlockTests(unittest.TestCase):
    def test_every_spelling_of_the_file_id(self):
        self.assertEqual(block_file_id({'object_id': 'f1'}), 'f1')
        self.assertEqual(block_file_id({'target_object_id': 'f2'}), 'f2')
        self.assertEqual(block_file_id({'file': {'hash': 'f3'}}), 'f3')
        self.assertEqual(block_file_id({}), '')

    def test_owner_is_the_imported_object_that_links_the_file(self):
        engine = Engine.__new__(Engine)
        engine.sid = 's'; engine.mapping = {'o1': 'x1'}
        engine.results = {'o1': {'target_id': 'x1'}}
        engine.collection_documents = {}
        engine.templates = Templates(engine)
        class Source:
            def object_detail(self, sid, fid):
                return {'properties': {'backlinks': ['gone', 'o1']}}
        engine.source = Source()
        self.assertEqual(engine.file_owner('f1'), 'o1')


if __name__ == '__main__':
    unittest.main()
