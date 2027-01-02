"""One template per destination type, and the glyph of a shared destination."""
import unittest
from unittest.mock import Mock, patch

from anytype_templates import Templates
from target_types import TypeMirror, glyph_for, icon_cid


class SharedEngine:
    """Contato, Empresa and Humano all land on the Profile of the mini app."""

    def __init__(self):
        self.plan = {}
        self.inv = {'types': [{'key': 'contact', 'id': 's1', 'name': 'Contato'},
                              {'key': 'company', 'id': 's2', 'name': 'Empresa'},
                              {'key': 'profile', 'id': 's3', 'name': 'Humano'}]}
        self.type_names = {'contact': 'Contato', 'company': 'Empresa', 'profile': 'Humano'}
        self.type_layouts = {}
        self.mapping = {}
        self.memberships = {}
        self.collection_documents = {}
        self.results = {}
        self.written_properties = {}
        self.property_owner = {}
        self.target = object()
        self.dest_sid = 'd1'

    def mirror_type(self, key, name='', **kw):
        return 'profile'

    def mirror_row(self, key):
        return {'name': 'Profile', 'adopted': True, 'id': 'type-profile', 'xkey': 'profile'}

    def mirror_handle(self, key):
        return 'type-profile'

    def type_icon(self, key, name=''):
        return icon_cid(glyph_for(key, name or self.type_names.get(key) or key))

    def create_once(self, kind, key, operation, request=None):
        return operation()

    def page_creation_request(self, *args, **kwargs):
        return {}


class OneTemplatePerTypeTests(unittest.TestCase):
    def mint(self, method):
        engine = SharedEngine()
        templates = Templates(engine)
        entries = {'a': {'type': 'contact'}, 'b': {'type': 'company'}, 'c': {'type': 'profile'}}
        for oid in entries:
            engine.mapping[oid] = 'x-' + oid
        made = []

        def create(api, sid, name, cols, type_key='page', issues=None, icon=None, **kw):
            made.append({'name': name, 'type_key': type_key, 'icon': icon})
            return 'tpl-' + str(len(made))

        with patch('anytype_templates.type_default_template', return_value=None):
            with patch('anytwo_backend.create_template', side_effect=create):
                minted = getattr(templates, method)(entries, {})
        return templates, minted, made

    def test_three_source_types_sharing_a_type_get_one_template(self):
        # The creation button showed three entries named “Profile”: the
        # import minted a blank template per SOURCE type, where the
        # destination has one type.
        templates, minted, made = self.mint('mint_early')
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0]['name'], 'Profile')
        self.assertEqual(minted[0]['shared_with'], ['company', 'contact', 'profile'])

    def test_the_source_type_that_is_the_destination_speaks_for_the_group(self):
        # Humano, not Empresa: the template of Profile wears a person.
        templates, minted, made = self.mint('mint_early')
        self.assertEqual(minted[0]['template_for'], 'profile')
        self.assertEqual(made[0]['icon'], icon_cid('user'))

    def test_every_source_type_of_the_group_follows_that_template(self):
        templates, minted, made = self.mint('mint_early')
        self.assertEqual(templates.template_of('company'), 'any2any:blank-template:profile')
        self.assertEqual(templates.template_of('contact'), 'any2any:blank-template:profile')

    def test_the_second_pass_adds_none_next_to_the_first(self):
        templates, minted, made = self.mint('mint_missing')
        self.assertEqual(len(made), 1)
        self.assertEqual(len(templates.rows), 1)

    def test_a_template_already_there_blocks_the_group(self):
        engine = SharedEngine()
        templates = Templates(engine)
        templates.rows['src-tpl'] = {'template_for': 'contact'}
        entries = {'b': {'type': 'company'}, 'c': {'type': 'profile'}}
        with patch('anytype_templates.type_default_template', return_value=None):
            with patch('anytwo_backend.create_template', side_effect=AssertionError):
                self.assertEqual(templates.mint_early(entries, {}), [])


class MintedTemplateResultTests(unittest.TestCase):
    def test_mirroring_values_ignores_a_template_with_no_result_row(self):
        # A minted template comes from no source object, so the results hold
        # no row for it. Read by key, it ended the import on a bare KeyError
        # ('any2any:blank-template:bookmark' in the 0.12.7 log) before the
        # views were converted.
        engine = Mock()
        engine.mapping = {'any2any:blank-template:bookmark': 'tpl'}
        engine.results = {}
        engine.memberships = {'any2any:blank-template:bookmark': {'c1'}}
        engine.written_properties = {}
        engine.property_owner = {}
        engine._skip = set()
        templates = Templates(engine)
        templates.rows = {'any2any:blank-template:bookmark': {'template_for': 'bookmark',
                                                              'minted': True}}
        with patch('anytype_templates.set_column_value') as write:
            templates.mirror_values()
        write.assert_not_called()


class SharedGlyphTests(unittest.TestCase):
    def mirror(self):
        decisions = {key: {'mode': 'existing', 'target_id': 'profile', 'target_name': 'Profile'}
                     for key in ('contact', 'company', 'profile')}
        return TypeMirror(None, 'd1', decisions=decisions)

    def test_the_icon_does_not_depend_on_which_source_type_ran_first(self):
        mirror = self.mirror()
        row = {'id': 'type-profile', 'xkey': 'profile', 'name': 'Profile'}
        for key, label in (('company', 'Empresa'), ('contact', 'Contato'), ('profile', 'Humano')):
            self.assertEqual(mirror.shared_glyph(row, key, label), 'user')

    def test_a_destination_of_its_own_keeps_its_glyph(self):
        mirror = self.mirror()
        row = {'id': 'type-book', 'xkey': 'livro', 'name': 'Livro'}
        self.assertEqual(mirror.shared_glyph(row, 'book', 'Livro / Artigo'), glyph_for('book', 'Livro / Artigo'))


if __name__ == '__main__':
    unittest.main()
