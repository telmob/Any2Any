import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from api_clients import (Anytype, Anytwo, APIError, destination_rows, ensure_apps,
                         is_one_to_one_space, with_builtin_types)

class API(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        path = urlsplit(self.path).path
        query = parse_qs(urlsplit(self.path).query)
        status=200
        if path=='/v2/spaces': data={'data':[{'id':'s1','name':'Source'}, {'id':'s2','name':'Achat'}, {'id':'dm','name':'1-to-1','space_type':'direct_chat'}],'has_more':False,'total':3}
        elif path=='/v2/spaces/s1/types': data={'data':[{'id':'type-page','key':'page','name':'Pages','layout':'basic'}],'has_more':False,'total':1}
        elif path=='/v2/spaces/s1/objects': data={'data':[{'id':'c1','name':'Livres','type':'collection'}, {'id':'b1','name':'Dune','type':'page'}], 'total':2, 'has_more':False}
        elif path=='/v2/spaces/s1/collections/c1/objects': data={'data':[{'id':'b1','name':'Dune','type':'page'}], 'total':1, 'has_more':False}
        elif path=='/v2/spaces/s1/objects/b1': data={'id':'b1','properties':{'name':'Dune'},'blocks':[]}
        elif path=='/v1/spaces': data={'spaces':[{'id':'d1','name':'Destination'},{'id':'d2','name':'Bao'}, {'id':'d3','name':'_agentrepo'}, {'id':'d4','name':'Archives'}]}
        elif path=='/v1/spaces/d1/types': data={'types':[{'id':'any','xKey':'any','name':'Any','builtIn':True},{'id':'t-livre','xKey':'livre','name':'Livre'},{'id':'t-page','xKey':'page','name':'Page'},{'id':'t-cache','xKey':'secret','name':'Caché','hidden':True}]}
        elif path=='/v1/spaces/d1/collections': data={'collections':[{'id':'z1','name':'Bin','hidden':True},{'id':'t1','name':'Livres','xKey':'livres'}]}
        elif path=='/v1/spaces/d5/types': data={'types':[{'id':'t-app','name':'Contacts','hidden':True},{'id':'t-prof','xKey':'profile','name':'Perfil'}]}
        elif path=='/v1/spaces/d6/types': data={'types':[{'id':'t-note','xKey':'note','name':'Nota'}]}
        elif path=='/v1/spaces/d6/collections': data={'collections':[{'id':'m1','xKey':'contact','name':'Contact','meta':{'defaultType':'profile'}},{'id':'m2','xKey':'organization','name':'Organisations','meta':{'defaultType':'profile'},'parentId':'m1'}]}
        elif path=='/v1/spaces/d5/collections': data={'collections':[{'id':'k1','xKey':'contact','name':'Contatos'},{'id':'k2','xKey':'person','name':'Pessoas'},{'id':'k3','xKey':'organization','name':'Organizações'}]}
        else:status=404;data={'message':'not found'}
        response=json.dumps(data).encode()
        self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(response)));self.end_headers();self.wfile.write(response)

class APIClientsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv=ThreadingHTTPServer(('127.0.0.1',0),API)
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True);cls.thread.start()
        cls.port=cls.srv.server_port
    @classmethod
    def tearDownClass(cls):cls.srv.shutdown();cls.srv.server_close()
    def test_anytype(self):
        client=Anytype(self.port,'example-key')
        self.assertEqual(client.check()['state'],'ok')
        self.assertEqual([x['name'] for x in client.spaces()], ['Achat','Source'])
        self.assertEqual([x['name'] for x in client.types('s1')],['Pages'])
        self.assertEqual(len(client.objects('s1')),2)
        self.assertEqual(client.members('s1','c1')[0]['name'],'Dune')
        self.assertEqual(client.object_detail('s1','b1')['id'],'b1')
    def test_one_to_one_filter_is_conservative(self):
        self.assertFalse(is_one_to_one_space({'name':'Conversation avec Alex'}))
        self.assertTrue(is_one_to_one_space({'space_type':'direct_chat'}))

    def test_anytwo(self):
        client=Anytwo(self.port)
        self.assertEqual([x['name'] for x in client.spaces()],['Archives','Destination'])
        self.assertEqual([x['name'] for x in client.collections('d1')],['Livres'])

    def test_destination_types_carry_profile_and_the_mini_apps(self):
        rows=Anytwo(self.port).types('d1')
        names=[x['name'] for x in rows]
        # The space's own type, Profile, and the mini app rows the import sets up.
        self.assertIn('Livre',names)
        self.assertIn('Profile',names)
        for label in ('Tasks','Bookmarks','Contacts','Areas','Projects','People','Organisations'):
            self.assertIn(label,names)
        # Task and Bookmark come through their apps only, never twice.
        self.assertEqual([x['value'] for x in rows if x['key']=='task'],['app:tasks'])
        self.assertEqual([x['value'] for x in rows if x['key']=='bookmark'],['app:bookmarks'])
        # Note is not a core type; system rows and hidden types are never offered.
        for absent in ('Note','Any','Page','Caché'):
            self.assertNotIn(absent,names)

    def test_a_space_to_be_created_gets_the_same_app_rows(self):
        rows=destination_rows([])
        apps=[x for x in rows if x.get('app')]
        self.assertEqual([x['name'] for x in apps],
                         ['Tasks','Bookmarks','Contacts','Areas','Projects','People','Organisations'])
        # Tasks, Bookmarks and Contacts are the mini apps themselves; the rest
        # are their collections.
        self.assertEqual([x['name'] for x in apps if x.get('miniapp')],['Tasks','Bookmarks','Contacts'])
        # Without a space, an app collection is known by its xKey only.
        self.assertEqual({x['collection_xkey'] for x in apps if x.get('collection_xkey')},
                         {'area','project','contact','person','organization'})
        self.assertEqual({x['collection_id'] for x in apps if x.get('collection_xkey')},{''})

    def test_a_space_that_already_names_its_task_type_is_not_doubled(self):
        rows=with_builtin_types([{'id':'t-task','key':'task','name':'Tarefa'}])
        self.assertEqual([x['name'] for x in rows if x['key']=='task'],['Tarefa'])
        self.assertEqual(len([x for x in rows if x.get('builtin')]),2)

    def test_app_rows_take_the_ids_and_names_the_space_has(self):
        rows=Anytwo(self.port).types('d5')
        contacts={x['value']:x for x in rows if x.get('app')=='contacts'}
        self.assertEqual(contacts['app:contacts']['collection_id'],'k1')
        self.assertEqual(contacts['app:people']['collection_name'],'Pessoas')
        self.assertEqual(contacts['app:organisations']['collection_id'],'k3')
        self.assertEqual({x['id'] for x in contacts.values()},{'t-prof'})
        self.assertEqual({x['type_name'] for x in contacts.values()},{'Perfil'})

    def test_no_note_is_left_under_the_list(self):
        self.assertEqual(Anytwo(self.port).types_with_notes('d1')[1],[])

    def test_the_mini_apps_are_set_up_once(self):
        calls=[]
        import api_clients
        original=api_clients.target_write
        api_clients.target_write=lambda api,path,body,**kw:calls.append((path,body)) or {}
        try:
            installed,notes=ensure_apps(Anytwo(self.port),'d5')
        finally:
            api_clients.target_write=original
        # d5 already has contact, person and organization: Tasks, Bookmarks
        # and the Collections app are set up, the Contacts app is not asked again.
        self.assertEqual(installed,['tasks','bookmarks','collections'])
        self.assertEqual([path for path,_ in calls],
                         ['/catalog/tasks/setup','/catalog/bookmarks/setup','/catalog/collections/setup'])
        self.assertEqual(calls[0][1],{'spaceId':'d5'})
        self.assertEqual(notes,[])

    def test_the_mini_apps_and_their_collections_are_shown(self):
        import api_clients
        roots=[{'id':'r-tasks','miniapp':{'bundle':'system:tasks/v1','pos':'PPPP'}},
               {'id':'r-book','miniapp':{'bundle':'system:bookmarks/v1','hidden':True}},
               {'id':'r-cont','miniapp':{'bundle':'system:contacts/v1'}}]
        cols=[{'id':'c-area','xKey':'area','name':'Areas','hidden':True},
              {'id':'c-proj','xKey':'project','name':'Projects'},
              {'id':'c-own','xKey':'livres','name':'Livres','hidden':True}]
        def fake_get(port,path,**kw):
            return {'records':roots} if path.endswith('/objects/query') else {'collections':cols}
        calls=[]
        original=(api_clients.local_get,api_clients.target_write)
        api_clients.local_get=fake_get
        api_clients.target_write=lambda api,path,body,**kw:calls.append((path,body,kw.get('method','POST'))) or {}
        try:
            shown,notes=api_clients.show_apps(Anytwo(self.port),'s1')
        finally:
            api_clients.local_get,api_clients.target_write=original
        # Tasks is already placed: untouched. Bookmarks is un-hidden and placed,
        # Contacts placed after it. Only the app collection is un-hidden.
        self.assertEqual(shown,['Bookmarks','Contacts','Areas'])
        self.assertEqual(calls[0],('/spaces/s1/properties/r-book/set/miniapp',
                                   {'patch':{'hidden':False,'pos':'PPPPV'}},'POST'))
        self.assertEqual(calls[1][1],{'patch':{'pos':'PPPPVV'}})
        self.assertEqual(calls[2],('/spaces/s1/collections/c-area',{'hidden':False},'PATCH'))
        self.assertEqual(len(calls),3)
        self.assertEqual(notes,[])

if __name__=='__main__':unittest.main()
