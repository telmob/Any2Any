"""Fidelity regressions proven by a real Anytype -> Anytwo migration.

Each case here reproduces something a full space migration got wrong in
December 2026 and had to be repaired by hand in the destination space.
"""
import unittest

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


if __name__ == '__main__':
    unittest.main()
