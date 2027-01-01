"""Page content is written in English."""
import re
import unittest

from migration import render_blocks
from page_text import TEXTS, language, notice, page_text


def fields(template):
    return {name: 'X' for name in re.findall(r'\{(\w+)\}', template)}


VIEWS = {'properties': {'name': 'Views'},
         'blocks': [{'type': 'dataview', 'id': 'v1'}, {'type': 'paragraph', 'text': 'Body'}]}


class PageTextTests(unittest.TestCase):
    def test_every_message_is_a_non_empty_string(self):
        for key, value in TEXTS.items():
            with self.subTest(key=key):
                self.assertIsInstance(value, str)
                self.assertTrue(value.strip())

    def test_language_is_always_english(self):
        for code in ('EN', 'de-DE', 'fr', None):
            self.assertEqual(language(code), 'en')

    def test_notices_carry_no_inline_markup(self):
        # Anytwo shows quote text verbatim, so "**" would appear on the page.
        for key, template in TEXTS.items():
            if key.startswith('notice.'):
                with self.subTest(key=key):
                    self.assertNotIn('**', notice(key, **fields(template)))

    def test_render_blocks_writes_english(self):
        markdown = render_blocks(VIEWS, {}, 'sid', {}, False, None, set())
        self.assertIn('> Warning: inline collection or view not imported.', markdown)
        self.assertIn('Body', markdown)

    def test_page_text_formats_fields(self):
        self.assertEqual(page_text('notice.file_skipped', name='a.pdf'), 'Warning: file not imported: a.pdf')


if __name__ == '__main__':
    unittest.main()
