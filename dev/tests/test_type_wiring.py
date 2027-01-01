"""Le miroir de types câblé dans l'import : objets, templates, reprise."""
import unittest
from unittest.mock import patch

from migration import Engine
from anytype_resume import ResumeSupport


class Source:
    """Un Anytype minimal : un type Tâches, un objet, un template, une collection."""

    def templates(self, sid):
        return [{'id': 'tpl', 'name': 'Violet', 'template_for': 'task', 'default': True}]

    def type_detail(self, sid, key):
        return {'properties': {'name': 'Tâches', 'icon': {'format': 'emoji', 'emoji': '✅'}},
                'layout': 'todo',
                'type_settings': {'property_definitions': [{'property': 'State', 'format': 'select'}]}}

    def object_detail(self, sid, oid):
        if oid == 'tpl':
            return {'type': 'template', 'template_for': 'task',
                    'properties': {'name': 'Violet', 'State': ['Pending']}, 'blocks': []}
        if oid == 'c':
            return {'type': 'collection', 'collection_items': ['a'], 'blocks': []}
        return {'type': 'task', 'properties': {'name': 'Task', 'State': ['Pending']}, 'blocks': []}


class FakeMirror:
    """Un miroir qui répond toujours : le câblage se teste sans destination."""

    instances = []

    def __init__(self, api, sid, *, create_once=None, warn=None, enabled=True, decisions=None):
        self.api, self.sid, self.enabled = api, sid, bool(enabled)
        self.rows, self.calls, self.detail = {}, [], ''
        self.decisions = dict(decisions or {})
        FakeMirror.instances.append(self)

    def state(self):
        return 'ok' if self.enabled else 'off'

    def ensure(self, key, name='', *, layout='', emoji=''):
        self.calls.append({'key': key, 'name': name, 'layout': layout, 'emoji': emoji})
        # Le nom tient compte de la décision de l'écran, comme le vrai miroir.
        choice = self.decisions.get(str(key)) or {}
        if choice.get('mode') == 'rename' and choice.get('name'):
            name = str(choice['name'])
        elif choice.get('mode') == 'existing' and choice.get('target_name'):
            name = str(choice['target_name'])
        row = {'id': 't-' + key, 'xkey': key + '_x', 'name': name, 'created': True,
               'glyph': 'list-checks', 'source_key': key, 'emoji': emoji}
        self.rows[key] = row
        return row

    def owner(self, key):
        row = self.rows.get(key)
        return ('type:' + row['id']) if row and row.get('id') else None

    def report_rows(self):
        return [{'source_key': key, 'target_id': row['id'], 'xkey': row['xkey'],
                 'name': row['name'], 'created': True, 'glyph': row['glyph'],
                 'source_emoji': row['emoji']} for key, row in sorted(self.rows.items())]


def run_import(mirror=FakeMirror, plan_extra=None, target_extra=None):
    item = {'id': 'a', 'name': 'Task', 'type': 'task'}
    collection = {'id': 'c', 'name': 'Tasks', 'type': 'collection'}
    inventory = {'all': [item, collection], 'objects': [item], 'collections': [collection],
                 'members': {'c': [item]},
                 'types': [{'id': 'task', 'key': 'task', 'name': 'Tâches', 'layout': 'todo',
                            'items': [item]}]}
    plan = {'source_space': {'id': 'src', 'name': 'Source'},
            'selection': {'kind': 'collection', 'collection_id': 'c'},
            'target': {'space_mode': 'create', 'space_name': 'Destination',
                       'collection_mode': 'create', 'collection_name': 'Tasks',
                       **(target_extra or {})},
            'mode': 'simple', 'files': False, 'follow_links': False, **(plan_extra or {})}
    columns = {}

    def add_column(api, sid, cid, name, key, kind, form):
        pid = 'prop-' + name
        columns.setdefault(cid, []).append({'id': pid, 'name': name, 'kind': kind, 'xFormat': form})
        return pid

    patches = [patch('anytwo_backend.server_version', return_value=(0, 5, 0)),
               patch('migration.create_space', return_value='dest'),
               patch('migration.create_collection', return_value='tasks'),
               patch('migration.create_object', return_value='page'),
               patch('anytwo_backend.create_template', return_value='template'),
               patch('migration.anytype_property_definitions', return_value={
                   'state': {'name': 'State', 'format': 'select',
                             'options': [{'name': 'Pending', 'color': 'yellow'}]}}),
               patch('migration.list_columns', side_effect=lambda api, sid, cid: columns.get(cid, [])),
               patch('migration.add_column', side_effect=add_column),
               patch('migration.set_column_value'), patch('migration.set_markdown'),
               patch('migration.create_saved_views', return_value=('views', [])),
               patch('anytype_templates.set_default_template'),
               patch('anytype_templates.set_column_value'),
               patch('anytype_templates.set_type_default_template')]
    if mirror is not None:
        patches.append(patch('migration.TypeMirror', mirror))
    started = []
    try:
        for entered in patches:
            started.append((entered, entered.start()))
        engine = Engine(Source(), object(), inventory, plan)
        report = list(engine.run())[-1]
    finally:
        for entered, _ in reversed(started):
            entered.stop()
    handles = {str(entered.attribute if hasattr(entered, 'attribute') else ''): value
               for entered, value in started}
    return report, engine, handles


class TypeWiringTests(unittest.TestCase):
    def setUp(self):
        FakeMirror.instances = []

    def test_object_and_template_are_born_as_the_mirrored_type(self):
        # L'identifiant voyage, jamais le xKey : les routes de l'espace ne
        # résolvent un type personnalisé que par son id.
        report, engine, handles = run_import()
        self.assertEqual(handles['create_object'].call_args.kwargs.get('type_key'), 't-task')
        self.assertEqual(handles['create_template'].call_args.kwargs.get('type_key'), 't-task')
        self.assertEqual([row['xkey'] for row in report['created']['types']], ['task_x'])
        # Le nom, la mise en page et l'emoji de la source arrivent au miroir.
        call = FakeMirror.instances[0].calls[0]
        self.assertEqual((call['key'], call['name'], call['layout'], call['emoji']),
                         ('task', 'Tâches', 'todo', '✅'))

    def test_the_type_gets_its_default_template(self):
        _, engine, handles = run_import()
        default = handles['set_type_default_template']
        default.assert_called_once_with(engine.target, 'dest', 't-task', 'template')
        self.assertEqual(engine.report['templates']['type_defaults'][0]['handle'], 't-task')

    def test_an_option_switched_off_keeps_the_historical_page(self):
        report, engine, handles = run_import(plan_extra={'mirror_types': False})
        self.assertFalse(FakeMirror.instances[0].enabled)
        self.assertEqual(handles['create_object'].call_args.kwargs.get('type_key'), 'page')
        self.assertNotIn('types', report['created'])

    def test_a_destination_without_types_still_imports_in_page(self):
        report, engine, handles = run_import(mirror=None)
        self.assertEqual(handles['create_object'].call_args.kwargs.get('type_key'), 'page')
        self.assertEqual(engine.type_warnings, set())
        self.assertTrue(engine.type_mirror_detail)
        self.assertEqual(engine.report.get('types', {}).get('unavailable'), engine.type_mirror_detail)

    def test_the_xkey_is_only_a_fallback_when_the_answer_has_no_id(self):
        class Idless(FakeMirror):
            def ensure(self, key, name='', *, layout='', emoji=''):
                row = FakeMirror.ensure(self, key, name, layout=layout, emoji=emoji)
                row['id'] = ''
                return row

        _, _, handles = run_import(mirror=Idless)
        self.assertEqual(handles['create_object'].call_args.kwargs.get('type_key'), 'task_x')

    def test_the_type_carries_the_columns_instead_of_a_twin_collection(self):
        # La collection jumelle d'un type était un lieu, pas un besoin : le
        # type porte ses colonnes, et la collection source reste intacte.
        _, engine, handles = run_import()
        self.assertEqual(engine.property_owner['a'], 'type:t-task')
        self.assertEqual({call.args[2] for call in handles['add_column'].call_args_list},
                         {'type:t-task'})
        self.assertEqual(engine.memberships['a'], {'tasks'})
        self.assertEqual(handles['create_collection'].call_count, 1)

    def test_the_template_of_the_type_is_completed_on_the_type(self):
        _, engine, _ = run_import()
        self.assertEqual(engine.property_owner['tpl'], 'type:t-task')

    def test_the_option_switched_off_gives_the_collection_back(self):
        _, engine, handles = run_import(plan_extra={'type_properties': False})
        self.assertEqual(engine.property_owner['a'], 'tasks')
        self.assertEqual({call.args[2] for call in handles['add_column'].call_args_list},
                         {'tasks'})

    def test_a_destination_refusing_columns_on_a_type_keeps_the_collection(self):
        class NoTypeColumns(FakeMirror):
            def owner(self, key):
                return None

        _, engine, handles = run_import(mirror=NoTypeColumns)
        self.assertEqual(engine.property_owner['a'], 'tasks')
        self.assertEqual({call.args[2] for call in handles['add_column'].call_args_list},
                         {'tasks'})

    # --- ce que l'écran a décidé, type par type -----------------------------
    def test_the_template_is_named_after_the_type_as_it_is_born(self):
        # Le client montre le nom du template derrière le bouton de création :
        # « Violet » ne dit rien du type, « Tarefa » si.
        _, engine, handles = run_import(target_extra={'type_mappings': [
            {'key': 'task', 'type_mode': 'rename', 'type_name': 'Tarefa'}]})
        self.assertEqual(handles['create_template'].call_args.args[2], 'Tarefa')
        self.assertEqual(engine.results['tpl']['name'], 'Tarefa')

    def test_the_template_carries_the_name_of_its_type_only(self):
        engine = Engine.__new__(Engine)
        engine.plan = {'target': {'type_mappings': [
            {'key': 'task', 'type_mode': 'rename', 'type_name': 'Tarefa'}]}}
        engine.template_labels, engine.type_names, engine.types = {}, {'task': 'Tâches'}, None
        # One template per type: its name is the type's, never the source's.
        self.assertEqual(engine.template_label('task', 'Violet'), 'Tarefa')
        self.assertEqual(engine.template_label('task', 'Template Anytype'), 'Tarefa')

    def test_the_box_on_a_type_row_also_creates_its_collection(self):
        report, engine, handles = run_import(target_extra={'type_mappings': [
            {'key': 'task', 'type_mode': 'same', 'type_collection': True}]})
        # Le type garde ses colonnes ; la collection demandée naît quand même,
        # sous le nom du type, et l'objet y entre.
        self.assertEqual(engine.property_owner['a'], 'type:t-task')
        self.assertIn('Tâches', report['created']['collections'])
        self.assertIn('type:task', engine.col_cache)
        self.assertIn(engine.col_cache['type:task'], engine.memberships['a'])

    def test_the_collection_of_an_adopted_type_takes_the_name_of_that_type(self):
        report, _, _ = run_import(target_extra={'type_mappings': [
            {'key': 'task', 'type_mode': 'existing', 'type_id': 't-native',
             'type_target_name': 'Task', 'type_collection': True}]})
        self.assertIn('Task', report['created']['collections'])

    def test_an_unticked_row_creates_no_collection_for_the_type(self):
        report, engine, _ = run_import(target_extra={'type_mappings': [
            {'key': 'task', 'type_mode': 'same'}]})
        self.assertNotIn('type:task', engine.col_cache)
        self.assertEqual(report['created']['collections'], ['Tasks'])

    def test_the_resume_fingerprint_carries_the_type(self):
        request = ResumeSupport.page_creation_request(object(), 'Task', ['tasks'], type_key='t-task')
        self.assertEqual(request['type'], 't-task')
        self.assertEqual(ResumeSupport.page_creation_request(object(), 'Task', [])['type'], 'page')


if __name__ == '__main__':
    unittest.main()
