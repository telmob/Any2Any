"""Le miroir de types : contrat lu, types créés, propriétés routées."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import target_contract
from api_clients import Anytwo, APIError, create_object, owner_path
from anytwo_backend import add_column, list_columns, set_column_value
from anytwo_backend import create_template
from target_types import (LUCIDE_PACK, TypeMirror, decisions_from, glyph_for,
                          icon_cid, mirrored, xkey_slug)

CONTRACT = {'paths': {
    '/v1/spaces': {'get': {}},
    '/v1/spaces/{spaceId}/objects': {'post': {}},
    '/v1/spaces/{spaceId}/types': {'get': {}, 'post': {}},
    '/v1/spaces/{spaceId}/types/{typeId}': {'get': {}, 'patch': {}},
    '/v1/spaces/{spaceId}/types/{typeId}/properties': {'get': {}, 'post': {}},
    '/v1/spaces/{spaceId}/collections/{collectionId}/properties': {'get': {}, 'post': {}},
}}


class Target(BaseHTTPRequestHandler):
    """Anytwo de destination : types, colonnes et objets, en mémoire."""

    serve_contract = True
    types = {}
    columns = {}
    objects = {}
    calls = []
    refuse_xkeys = set()
    # xKey -> id of a type that already holds it, revealed only by the 409.
    conflict_xkeys = {}
    refuse_glyph = False
    reject_types = set()
    # Le serveur ne résout un type personnalisé que par son identifiant :
    # seuls les types du noyau ont un xKey qui lui est égal.
    core_types = {'page', 'template', 'dataview'}
    owner_handles = 'id'
    ignore_patch = False

    def log_message(self, *args):
        pass

    def _send(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(length) or b'{}') if length else {}

    def do_GET(self):
        path = urlsplit(self.path).path
        Target.calls.append(('GET', path))
        if path == '/v1/openapi.json':
            return self._send(200, CONTRACT) if Target.serve_contract else self._send(404, {'message': 'absent'})
        if path == '/v1/spaces/d1/types':
            return self._send(200, {'types': list(Target.types.values())})
        parts = path.strip('/').split('/')
        if len(parts) == 6 and parts[3] in ('types', 'collections') and parts[5] == 'properties':
            owner = parts[4]
            if parts[3] == 'types' and owner.startswith('t-') != (Target.owner_handles == 'id'):
                return self._send(404, {'message': 'unknown type handle'})
            return self._send(200, {'properties': Target.columns.get(owner, [])})
        if len(parts) == 5 and parts[3] == 'types' and parts[4] in Target.types:
            return self._send(200, {'type': Target.types[parts[4]]})
        return self._send(404, {'message': 'not found'})

    def do_POST(self):
        path = urlsplit(self.path).path
        body = self._body()
        Target.calls.append(('POST', path, body))
        parts = path.strip('/').split('/')
        if path == '/v1/spaces/d1/types':
            xkey = str(body.get('xKey') or '')
            if xkey in Target.refuse_xkeys:
                return self._send(400, {'message': 'xKey already used'})
            if xkey in Target.conflict_xkeys:
                holder = Target.conflict_xkeys[xkey]
                Target.types[holder] = {'id': holder, 'xKey': xkey, 'name': body.get('name')}
                return self._send(409, {'code': 'type.xkey_conflict',
                                        'message': 'xKey already in use by another type in this space',
                                        'details': {'existingTypeId': holder, 'xKey': xkey}})
            if Target.refuse_glyph and body.get('iconCid'):
                return self._send(422, {'message': 'icon glyph unknown'})
            if body.get('icon'):
                return self._send(400, {'message': 'unknown field icon'})
            identifier = 't-' + xkey
            Target.types[identifier] = {'id': identifier, 'xKey': xkey, 'name': body.get('name'),
                                       'iconCid': body.get('iconCid')}
            return self._send(200, {'typeId': identifier, 'xKey': xkey})
        if path == '/v1/spaces/d1/objects':
            handle = str(body.get('type'))
            if handle in Target.reject_types:
                return self._send(400, {'message': 'unknown type'})
            if handle not in Target.core_types and handle not in Target.types:
                return self._send(404, {'code': 'type.not_found', 'message': 'type not found'})
            identifier = 'o%d' % (len(Target.objects) + 1)
            Target.objects[identifier] = body
            return self._send(200, {'objectId': identifier})
        if len(parts) == 6 and parts[3] in ('types', 'collections') and parts[5] == 'properties':
            owner = parts[4]
            pid = 'p%d' % (sum(len(v) for v in Target.columns.values()) + 1)
            Target.columns.setdefault(owner, []).append(
                {'id': pid, 'name': body.get('name'), 'kind': body.get('kind'),
                 'xFormat': body.get('xFormat')})
            return self._send(200, {'propId': pid})
        if len(parts) == 7 and parts[3] == 'properties' and parts[5] == 'set':
            return self._send(200, {'ok': True})
        return self._send(404, {'message': 'not found'})

    def do_PATCH(self):
        path = urlsplit(self.path).path
        body = self._body()
        Target.calls.append(('PATCH', path, body))
        parts = path.strip('/').split('/')
        if len(parts) == 5 and parts[3] == 'types' and parts[4] in Target.types:
            if not Target.ignore_patch:
                Target.types[parts[4]].setdefault('meta', {}).update(body.get('meta') or {})
            return self._send(200, {'type': Target.types[parts[4]]})
        return self._send(404, {'message': 'not found'})


class TypeMirrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), Target)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.port = cls.srv.server_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        Target.types, Target.columns, Target.objects, Target.calls = {}, {}, {}, []
        Target.refuse_xkeys, Target.reject_types = set(), set()
        Target.conflict_xkeys = {}
        Target.refuse_glyph = False
        Target.serve_contract = True
        Target.owner_handles = 'id'
        Target.ignore_patch = False
        target_contract.reset()
        self.api = Anytwo(self.port)

    # --- contrat ---------------------------------------------------------
    def test_route_shape_ignores_parameter_names_and_prefix(self):
        self.assertEqual(target_contract.route_shape('/v1/spaces/{spaceId}/types'), '/spaces/{}/types')
        self.assertEqual(target_contract.route_shape('/spaces/{sid}/types/'), '/spaces/{}/types')

    def test_contract_answers_true_false_and_unknown(self):
        self.assertTrue(target_contract.supports(self.api, 'types_create'))
        self.assertFalse(target_contract.supports(self.api, 'type_patch') is None)
        target_contract.reset()
        Target.serve_contract = False
        self.assertIsNone(target_contract.supports(self.api, 'types_create'))

    def test_absent_contract_route_disables_the_mirror(self):
        target_contract.reset()
        Target.serve_contract = True
        CONTRACT['paths'].pop('/v1/spaces/{spaceId}/types')
        try:
            target_contract.reset()
            mirror = TypeMirror(self.api, 'd1')
            self.assertEqual(mirror.state(), 'absent')
            self.assertIsNone(mirror.ensure('note', 'Note'))
        finally:
            CONTRACT['paths']['/v1/spaces/{spaceId}/types'] = {'get': {}, 'post': {}}
            target_contract.reset()

    # --- création et réutilisation ----------------------------------------
    def test_type_is_created_once_with_a_glyph(self):
        mirror = TypeMirror(self.api, 'd1')
        row = mirror.ensure('note', 'Note')
        self.assertEqual(row['xkey'], 'note')
        # La route des types refuse le champ « icon » : le glyphe voyage dans
        # l'enveloppe iconCid, la seule que le client sache relire.
        saved = Target.types[row['id']]['iconCid']
        self.assertTrue(saved.startswith('icon:v2:'), saved)
        self.assertEqual(json.loads(saved.removeprefix('icon:v2:')),
                         {'assignment': {'kind': 'pack',
                                         'ref': {'packId': LUCIDE_PACK, 'glyphId': 'sticky-note'}},
                          'color': 'grey'})
        self.assertIs(mirror.ensure('note', 'Note'), row)
        self.assertEqual(sum(1 for call in Target.calls if call[0] == 'POST'), 1)

    def test_existing_destination_type_is_reused_by_name(self):
        Target.types['t-livre'] = {'id': 't-livre', 'xKey': 'livre', 'name': 'Livre'}
        mirror = TypeMirror(self.api, 'd1')
        row = mirror.ensure('book', 'Livre')
        self.assertEqual((row['id'], row['created']), ('t-livre', False))
        self.assertFalse([call for call in Target.calls if call[0] == 'POST'])

    def test_refused_xkey_falls_back_to_a_suffixed_one(self):
        Target.refuse_xkeys = {'note'}
        row = TypeMirror(self.api, 'd1').ensure('note', 'Note')
        self.assertTrue(row['xkey'].startswith('note_'))
        self.assertNotEqual(row['xkey'], 'note')

    def test_an_xkey_conflict_reuses_the_type_that_holds_it(self):
        # "area" belongs to the Tasks app collection; the hashed xKey was
        # created by an earlier attempt whose answer was lost.
        hashed = xkey_slug('Área', 'type:area')
        Target.conflict_xkeys = {hashed: 't-old'}
        warnings = []
        row = TypeMirror(self.api, 'd1', warn=warnings.append).ensure('area', 'Área')
        self.assertEqual((row['id'], row['created']), ('t-old', False))
        self.assertFalse([call for call in Target.calls
                          if call[0] == 'POST' and call[2].get('xKey') == 'area'])
        self.assertTrue(any('reused' in message for message in warnings))

    def test_reserved_handle_is_never_proposed_bare(self):
        row = TypeMirror(self.api, 'd1').ensure('task', 'Task')
        self.assertNotEqual(row['xkey'], 'task')
        self.assertTrue(row['xkey'].startswith('task_'))

    def test_refused_glyph_still_creates_the_type(self):
        Target.refuse_glyph = True
        row = TypeMirror(self.api, 'd1').ensure('note', 'Note')
        self.assertIsNone(Target.types[row['id']]['iconCid'])

    def test_the_glyph_envelope_is_empty_without_a_glyph(self):
        self.assertEqual(icon_cid(''), '')
        self.assertIn('"glyphId":"book"', icon_cid('book'))

    def test_system_types_are_not_mirrored(self):
        mirror = TypeMirror(self.api, 'd1')
        self.assertFalse(mirrored('template'))
        self.assertIsNone(mirror.ensure('template', 'Template'))
        self.assertIsNone(mirror.ensure('note', 'Note', layout='participant'))

    def test_disabled_mirror_stays_silent(self):
        mirror = TypeMirror(self.api, 'd1', enabled=False)
        self.assertEqual(mirror.state(), 'off')
        self.assertIsNone(mirror.ensure('note', 'Note'))
        self.assertFalse(Target.calls)

    # --- la décision de l'écran ---------------------------------------------
    def test_decisions_are_read_by_source_key_and_default_to_the_source_name(self):
        table = decisions_from([{'key': 'ot-goal', 'type_mode': 'rename', 'type_name': 'Objectif'},
                                {'key': 'ot-task', 'type_mode': 'existing', 'type_id': 't-task',
                                 'type_target_name': 'Task'},
                                {'key': 'ot-note', 'type_mode': 'inventé'},
                                {'collection_mode': 'create'}])
        self.assertEqual(table['ot-goal']['mode'], 'rename')
        self.assertEqual(table['ot-task']['target_id'], 't-task')
        # Un mode que l'écran n'a jamais envoyé ne casse pas l'import.
        self.assertEqual(table['ot-note']['mode'], 'same')
        self.assertEqual(len(table), 3)

    def test_two_source_types_of_one_layout_stay_two_types(self):
        # Le cas qui a motivé l'écran : Anytype donne la même mise en page à
        # Objectif et à Tâche, et ce sont deux types.
        mirror = TypeMirror(self.api, 'd1')
        goal = mirror.ensure('ot-goal', 'Objectif', layout='todo')
        task = mirror.ensure('ot-task', 'Tâche', layout='todo')
        self.assertNotEqual(goal['id'], task['id'])
        self.assertEqual({goal['name'], task['name']}, {'Objectif', 'Tâche'})

    def test_rename_creates_the_type_under_the_chosen_name(self):
        mirror = TypeMirror(self.api, 'd1', decisions=decisions_from(
            [{'key': 'ot-goal', 'type_mode': 'rename', 'type_name': 'Cible'}]))
        row = mirror.ensure('ot-goal', 'Objectif')
        self.assertEqual((row['name'], row['xkey']), ('Cible', 'cible'))
        self.assertEqual(Target.types[row['id']]['name'], 'Cible')

    def test_an_existing_destination_type_is_adopted_without_creating_anything(self):
        Target.types['t-task'] = {'id': 't-task', 'xKey': 'task', 'name': 'Task'}
        Target.columns['t-task'] = [{'id': 'p1', 'name': 'Status', 'kind': 'string'}]
        mirror = TypeMirror(self.api, 'd1', decisions=decisions_from(
            [{'key': 'ot-tarefa', 'type_mode': 'existing', 'type_id': 't-task',
              'type_target_name': 'Task'}]))
        row = mirror.ensure('ot-tarefa', 'Tarefa')
        self.assertEqual((row['id'], row['created'], row['adopted']), ('t-task', False, True))
        self.assertFalse([call for call in Target.calls if call[0] == 'POST'])
        # Un type que l'espace possédait garde ses colonnes : les propriétés
        # importées vont sur la collection, pas dans le type des autres objets.
        warnings = []
        adopted = TypeMirror(self.api, 'd1', warn=warnings.append, decisions=mirror.decisions)
        adopted.ensure('ot-tarefa', 'Tarefa')
        self.assertIsNone(adopted.owner('ot-tarefa'))
        self.assertTrue(any('Task' in message for message in warnings))
        self.assertEqual([column['name'] for column in Target.columns['t-task']], ['Status'])

    def test_an_adopted_type_is_found_by_xkey_when_the_space_is_brand_new(self):
        Target.types['t-bookmark'] = {'id': 't-bookmark', 'xKey': 'bookmark', 'name': 'Favori'}
        mirror = TypeMirror(self.api, 'd1', decisions=decisions_from(
            [{'key': 'ot-fav', 'type_mode': 'existing', 'type_id': 'bookmark'}]))
        self.assertEqual(mirror.ensure('ot-fav', 'Favoritos')['id'], 't-bookmark')

    def test_a_vanished_destination_type_warns_and_recreates_the_source_one(self):
        warnings = []
        mirror = TypeMirror(self.api, 'd1', warn=warnings.append, decisions=decisions_from(
            [{'key': 'ot-tarefa', 'type_mode': 'existing', 'type_id': 't-disparu',
              'type_target_name': 'Disparu'}]))
        row = mirror.ensure('ot-tarefa', 'Tarefa')
        self.assertEqual((row['name'], row['created']), ('Tarefa', True))
        self.assertTrue(any('introuvable' in message for message in warnings))

    def test_no_type_asked_means_no_type_created(self):
        mirror = TypeMirror(self.api, 'd1', decisions=decisions_from(
            [{'key': 'ot-note', 'type_mode': 'page'}]))
        self.assertIsNone(mirror.ensure('ot-note', 'Nota'))
        self.assertFalse([call for call in Target.calls if call[0] == 'POST'])
        self.assertIsNone(mirror.owner('ot-note'))

    def test_the_report_says_what_each_type_became(self):
        Target.types['t-task'] = {'id': 't-task', 'xKey': 'task', 'name': 'Task'}
        mirror = TypeMirror(self.api, 'd1', decisions=decisions_from(
            [{'key': 'ot-tarefa', 'type_mode': 'existing', 'type_id': 't-task'},
             {'key': 'ot-goal', 'type_mode': 'rename', 'type_name': 'Cible'}]))
        mirror.ensure('ot-tarefa', 'Tarefa')
        mirror.ensure('ot-goal', 'Objectif')
        rows = {row['source_key']: row for row in mirror.report_rows()}
        self.assertEqual((rows['ot-tarefa']['mode'], rows['ot-tarefa']['adopted']), ('existing', True))
        self.assertEqual((rows['ot-goal']['mode'], rows['ot-goal']['name'],
                          rows['ot-goal']['source_name']), ('rename', 'Cible', 'Objectif'))

    # --- glyphes -----------------------------------------------------------
    def test_glyph_is_found_by_key_name_or_layout(self):
        self.assertEqual(glyph_for('book', 'Livres'), 'book')
        self.assertEqual(glyph_for('custom1', 'Minhas tarefas'), 'list-checks')
        self.assertEqual(glyph_for('custom2', 'Reiseplanung'), 'plane')
        self.assertEqual(glyph_for('custom3', 'Sans rapport', 'note'), 'sticky-note')
        self.assertEqual(glyph_for('custom4', 'Sans rapport'), 'shapes')

    def test_xkey_slug_is_ascii_and_stable(self):
        self.assertEqual(xkey_slug('Nota de aula'), 'nota_de_aula')
        self.assertEqual(xkey_slug('Ação'), 'acao')
        self.assertEqual(xkey_slug('Ação', 'x'), xkey_slug('Ação', 'x'))

    # --- propriétés ---------------------------------------------------------
    def test_owner_path_routes_collections_and_types(self):
        self.assertEqual(owner_path('c1'), ('collections', 'c1'))
        self.assertEqual(owner_path('type:t-note'), ('types', 't-note'))

    def test_columns_are_read_and_written_on_the_type_route(self):
        mirror = TypeMirror(self.api, 'd1')
        row = mirror.ensure('note', 'Note')
        owner = mirror.owner('note')
        self.assertEqual(owner, 'type:' + row['id'])
        pid = add_column(self.api, 'd1', owner, 'Année', 'annee', 'number')
        self.assertEqual([column['name'] for column in list_columns(self.api, 'd1', owner)], ['Année'])
        set_column_value(self.api, 'd1', 'o1', owner, pid, 1965)
        self.assertIn(('POST', '/v1/spaces/d1/types/%s/properties' % row['id'],
                       {'name': 'Année', 'xKey': 'annee', 'kind': 'number'}), Target.calls)
        self.assertTrue(any(call[1] == '/v1/spaces/d1/properties/o1/set/' + row['id']
                            for call in Target.calls))

    def test_owner_falls_back_to_the_xkey(self):
        Target.owner_handles = 'xkey'
        mirror = TypeMirror(self.api, 'd1')
        mirror.ensure('note', 'Note')
        self.assertEqual(mirror.owner('note'), 'type:note')

    # --- objets --------------------------------------------------------------
    def test_object_is_created_with_the_id_of_its_mirrored_type(self):
        row = TypeMirror(self.api, 'd1').ensure('book', 'Livre')
        oid = create_object(self.api, 'd1', 'Dune', ['c1'], type_key=row['id'])
        self.assertEqual(Target.objects[oid]['type'], row['id'])

    def test_an_xkey_is_not_a_handle_the_destination_resolves(self):
        # Le serveur répond « type.not_found » à un xKey de type personnalisé :
        # c'est le 404 qui faisait naître tout l'import en page.
        row = TypeMirror(self.api, 'd1').ensure('book', 'Livre')
        warnings = []
        oid = create_object(self.api, 'd1', 'Dune', [], type_key=row['xkey'],
                            icon_warnings=warnings)
        self.assertEqual(Target.objects[oid]['type'], 'page')
        self.assertTrue(any(row['xkey'] in message for message in warnings))

    def test_unknown_type_degrades_to_page_with_a_warning(self):
        row = TypeMirror(self.api, 'd1').ensure('book', 'Livre')
        Target.reject_types = {row['id']}
        warnings = []
        oid = create_object(self.api, 'd1', 'Dune', ['c1'], type_key=row['id'],
                            icon_warnings=warnings)
        self.assertEqual(Target.objects[oid]['type'], 'page')
        self.assertTrue(any(row['id'] in message for message in warnings))

    def test_a_template_degrades_to_page_instead_of_being_lost(self):
        # Sans ce repli, le type refusé coûtait le template lui-même : le log
        # de l'import ne montrait que des noms de templates en échec.
        issues = []
        oid = create_template(self.api, 'd1', 'Template Anytype', ['c1'],
                              type_key='notas_de_aula', issues=issues)
        self.assertEqual(Target.objects[oid]['type'], 'page')
        self.assertIn('template', Target.objects[oid]['collections'])
        self.assertTrue(any('notas_de_aula' in message for message in issues))

    def test_a_template_of_a_mirrored_type_is_born_as_that_type(self):
        row = TypeMirror(self.api, 'd1').ensure('book', 'Livre')
        issues = []
        oid = create_template(self.api, 'd1', 'Book template', [], type_key=row['id'],
                              issues=issues)
        self.assertEqual(Target.objects[oid]['type'], row['id'])
        self.assertEqual(issues, [])

    def test_type_default_template_is_confirmed(self):
        from anytwo_backend import set_type_default_template
        row = TypeMirror(self.api, 'd1').ensure('note', 'Note')
        set_type_default_template(self.api, 'd1', row['id'], 'o9')
        self.assertEqual(Target.types[row['id']]['meta']['defaultTemplate'], 'o9')
        Target.ignore_patch = True
        with self.assertRaises(APIError):
            set_type_default_template(self.api, 'd1', row['id'], 'o9')


if __name__ == '__main__':
    unittest.main()
