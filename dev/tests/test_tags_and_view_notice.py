"""Tags read as raw option ids, and the notice that says why a view is missing."""
import unittest
from unittest.mock import Mock

from api_clients import APIError
from migration import Engine, render_blocks


class OptionNameTests(unittest.TestCase):
    """The detailed read answers a select with an option id, never a name."""

    OPTION = 'bafyreidsyyzfs6c3igzdmmrkx2f5ouq6ltp4apva2q2f6f2vekojvq3d4u'

    def engine(self, answer=None, error=None):
        engine = Mock()
        engine._option_names = {}
        engine.sid = 'source-space'
        engine.source = Mock()
        if error is not None:
            engine.source.object_detail.side_effect = error
        else:
            engine.source.object_detail.return_value = answer
        engine.option_name = lambda oid: Engine.option_name(engine, oid)
        return engine

    def test_the_option_object_names_the_tag(self):
        engine = self.engine({'kind': 'property_option',
                              'properties': {'name': 'Negociação e Contratos'}})
        self.assertEqual(Engine.option_name(engine, self.OPTION), 'Negociação e Contratos')

    def test_the_source_is_asked_once_for_the_same_option(self):
        engine = self.engine({'properties': {'name': 'Documentação'}})
        Engine.option_name(engine, self.OPTION)
        Engine.option_name(engine, self.OPTION)
        self.assertEqual(engine.source.object_detail.call_count, 1)

    def test_an_unreadable_option_has_no_name(self):
        engine = self.engine(error=APIError('HTTP 410', 410))
        self.assertEqual(Engine.option_name(engine, self.OPTION), '')

    def test_an_option_named_with_its_own_id_is_no_name(self):
        engine = self.engine({'properties': {'name': self.OPTION}})
        self.assertEqual(Engine.option_name(engine, self.OPTION), '')

    def test_the_raw_id_never_becomes_a_tag(self):
        engine = self.engine({'properties': {'name': 'Investimento'}})
        issues = set()
        self.assertEqual(Engine.option_values(engine, [self.OPTION], 'Matéria', issues),
                         ['Investimento'])
        self.assertFalse(issues)

    def test_a_name_the_source_already_gave_is_left_alone(self):
        engine = self.engine({'properties': {'name': 'never asked'}})
        issues = set()
        self.assertEqual(Engine.option_values(engine, ['Homelab', 'Linux'], 'Tag', issues),
                         ['Homelab', 'Linux'])
        self.assertEqual(engine.source.object_detail.call_count, 0)

    def test_an_unnamed_option_is_dropped_and_reported(self):
        engine = self.engine(error=APIError('HTTP 410', 410))
        issues = set()
        self.assertEqual(Engine.option_values(engine, [self.OPTION], 'Tag', issues), [])
        self.assertTrue(any('Tag' in issue for issue in issues))

    def test_a_single_value_stays_single(self):
        engine = self.engine({'properties': {'name': 'Investimento'}})
        self.assertEqual(Engine.option_values(engine, self.OPTION, 'Matéria', set()),
                         'Investimento')


class ViewNoticeTests(unittest.TestCase):
    """The page says why the view is missing, and only after the attempt."""

    def render(self, block):
        issues = set()
        text = render_blocks({'blocks': [block]}, {}, 'space', {}, False,
                             lambda *a, **k: None, issues)
        return text if isinstance(text, str) else '\n'.join(text), issues

    def test_a_view_that_failed_carries_its_reason(self):
        text, issues = self.render({'type': 'dataview',
                                    'unsupported_reason': 'Anytype set built on the relation “type”'})
        self.assertIn('Anytype set built on the relation “type”', text)
        self.assertIn('not imported', text)

    def test_without_a_reason_the_plain_notice_is_kept(self):
        text, issues = self.render({'type': 'dataview'})
        self.assertIn('not imported', text)

    def test_a_converted_view_writes_no_notice(self):
        text, issues = self.render({'type': 'any2any_inline_view', 'markdown': 'TABLE'})
        self.assertIn('TABLE', text)
        self.assertNotIn('not imported', text)


if __name__ == '__main__':
    unittest.main()
