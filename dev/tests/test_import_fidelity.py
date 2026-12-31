"""Fidelity regressions proven by a real Anytype -> Anytwo migration.

Each case here reproduces something a full space migration got wrong in
December 2026 and had to be repaired by hand in the destination space.
"""
import unittest
from unittest.mock import Mock, patch

from anytype_templates import Templates
from migration import bookmark_block_ref, render_blocks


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


if __name__ == '__main__':
    unittest.main()
