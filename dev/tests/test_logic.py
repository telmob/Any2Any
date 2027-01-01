import unittest
from api_clients import clean_items, APIError
from logic import build_inventory, simulate, identify_links, property_state, summary_inventory

class FakeSource:
    def types(self, sid):
        return [{'id':'type-page', 'key':'page', 'name':'Pages', 'layout':'basic', 'property_definitions': []}]
    def objects(self, sid):
        return clean_items([
            {'id':'c','name':'Collection X','type':'collection'},
            {'id':'a','name':'Alpha','type':'page','properties':[]},
            {'id':'b','name':'Beta','type':'page','properties':[]},
            {'id':'z','name':'Zeta','type':'page','properties':[]}])
    def members(self, sid, cid):
        return clean_items([{'id':'a','name':'Alpha','type':'page'},
                            {'id':'b','name':'Beta','type':'page'}])
    def object_detail(self, sid, oid):
        return {'blocks':[{'type':'link','target_id':'z'}]} if oid=='a' else {}

class LogicTests(unittest.TestCase):
    def test_inventory(self):
        inv=build_inventory(FakeSource(),'s')
        self.assertEqual([x['id'] for x in inv['collections']], ['c'])
        self.assertEqual([x['id'] for x in inv['standalone']], ['z'])
        self.assertEqual(len(inv['members']['c']), 2)

    def test_types_include_collection_members(self):
        inv=build_inventory(FakeSource(),'s')
        self.assertEqual(len(inv['types']),1)
        self.assertEqual(inv['types'][0]['name'],'Pages')
        self.assertEqual({x['id'] for x in inv['types'][0]['items']},{'a','b','z'})

    def test_multiple_types_simulation(self):
        inv=build_inventory(FakeSource(),'s')
        plan={'source_space':{'id':'s','name':'Source'},
              'selection':{'kind':'types','type_keys':['page']},
              'target':{'space_mode':'create','space_name':'Destination',
                        'type_mappings':[{'key':'page','collection_mode':'none'}]},
              'follow_links':False,'files':False}
        log='\n'.join(simulate(FakeSource(), inv,plan))
        self.assertIn('TYPE : Pages — 3 objets',log)
        self.assertIn('sans collection',log)
        self.assertIn('3 object(s)',log)

    def test_custom_fields_require_collection(self):
        self.assertEqual(property_state({'property_definitions':[{'name':'Year'}]},[]),'yes')
        self.assertEqual(property_state({'property_definitions':[]},[{'raw':{'properties':[]}}]),'no')
        self.assertEqual(property_state({'property_definitions':[]},[{'raw':{}}]),'unknown')
        self.assertEqual(property_state({'property_definitions':[{'name':'Created by'}, {'name':'Last Modified Date'}]},[]),'no')

        class WithProps(FakeSource):
            def types(self,sid):
                return [{'id':'type-page','key':'page','name':'Pages',
                         'property_definitions':[{'name':'Status'}]}]
        inv=build_inventory(WithProps(),'s')
        self.assertTrue(summary_inventory(inv)['types'][0]['requires_collection'])
        plan={'source_space':{'id':'s','name':'Source'},
              'selection':{'kind':'types','type_keys':['page']},
              'target':{'space_mode':'create','space_name':'Destination',
                        'type_mappings':[{'key':'page','collection_mode':'none'}]},
              'follow_links':False,'files':False}
        with self.assertRaisesRegex(APIError,'must be imported into a collection'):
            list(simulate(WithProps(),inv,plan))
        plan['target']['type_mappings']=[{'key':'page','collection_mode':'create','collection_name':'Pages'}]
        self.assertIn('nouvelle collection « Pages »','\n'.join(simulate(WithProps(),inv,plan)))

    def test_individual_with_props_requires_type_mapping(self):
        class WithProps(FakeSource):
            def types(self,sid):
                return [{'id':'type-page','key':'page','name':'Pages',
                         'property_definitions':[{'name':'Tags'}]}]
        inv=build_inventory(WithProps(),'s')
        plan={'source_space':{'id':'s','name':'Source'},
              'selection':{'kind':'objects','ids':['a']},
              'target':{'space_mode':'create','space_name':'Destination'},
              'follow_links':False,'files':False}
        with self.assertRaisesRegex(APIError,'is required'):
            list(simulate(WithProps(),inv,plan))
        plan['target']['type_mappings']=[{'key':'page','collection_mode':'create','collection_name':'Pages personnalisées'}]
        self.assertIn('Pages personnalisées','\n'.join(simulate(WithProps(),inv,plan)))

    def test_each_type_announces_the_destination_chosen_for_it(self):
        inv=build_inventory(FakeSource(),'s')
        plan={'source_space':{'id':'s','name':'Source'},'selection':{'kind':'space'},
              'target':{'space_mode':'create','space_name':'Destination',
                        'type_mappings':[{'key':'page','type_mode':'rename','type_name':'Notes'}]},
              'follow_links':False,'files':False}
        log='\n'.join(simulate(FakeSource(),inv,plan))
        self.assertIn('TYPE « Pages » → type Anytwo « Notes »',log)
        plan['target']['type_mappings']=[{'key':'page','type_mode':'existing','type_id':'t-task',
                                          'type_target_name':'Task'}]
        self.assertIn('existing Anytwo type “Task”','\n'.join(simulate(FakeSource(),inv,plan)))
        plan['target']['type_mappings']=[{'key':'page','type_mode':'page'}]
        self.assertIn('→ Anytwo Page type','\n'.join(simulate(FakeSource(),inv,plan)))
        # Anytype's own Page type lands on Anytwo's Page when nothing else
        # was chosen: no second page type named "Pages" or "Página".
        for mappings in ([], [{'key':'page','type_mode':'same'}]):
            plan['target']['type_mappings']=mappings
            log='\n'.join(simulate(FakeSource(),inv,plan))
            self.assertIn('TYPE “Pages” → Anytwo Page type',log)
            self.assertNotIn('TYPE « Pages » → type Anytwo « Pages »',log)

    def test_the_box_on_a_type_announces_its_collection(self):
        inv=build_inventory(FakeSource(),'s')
        plan={'source_space':{'id':'s','name':'Source'},'selection':{'kind':'space'},
              'target':{'space_mode':'create','space_name':'Destination',
                        'type_mappings':[{'key':'page','type_mode':'rename','type_name':'Pages',
                                          'type_collection':True}]},
              'follow_links':False,'files':False}
        self.assertIn('collection « Pages » créée à côté du type',
                      '\n'.join(simulate(FakeSource(),inv,plan)))
        # The name follows the type as born in Anytwo, not the source.
        plan['target']['type_mappings']=[{'key':'page','type_mode':'rename','type_name':'Notes',
                                          'type_collection':True}]
        self.assertIn('collection « Notes » créée à côté du type',
                      '\n'.join(simulate(FakeSource(),inv,plan)))
        plan['target']['type_mappings']=[{'key':'page','type_mode':'rename','type_name':'Notes'}]
        self.assertNotIn('créée à côté du type','\n'.join(simulate(FakeSource(),inv,plan)))

    def test_the_source_page_type_is_never_mirrored(self):
        from target_types import TypeMirror, effective_mode, is_source_page
        self.assertTrue(is_source_page('page'))
        self.assertTrue(is_source_page('ot-page'))
        self.assertFalse(is_source_page('pagina'))
        self.assertEqual(effective_mode('page', {}), 'page')
        self.assertEqual(effective_mode('page', {'mode':'same'}), 'page')
        self.assertEqual(effective_mode('page', {'mode':'rename','name':'Notes'}), 'rename')
        self.assertEqual(effective_mode('goal', {}), 'same')
        # No request at all: the mirror answers before it reads the space.
        class NoNetwork:
            port = 1
            def __getattr__(self, name):
                raise AssertionError('no request expected, got ' + name)
        mirror = TypeMirror(NoNetwork(), 'space', decisions={})
        self.assertIsNone(mirror.ensure('page', 'Página', layout='basic'))
        self.assertNotIn('page', mirror.rows)

    def test_an_incomplete_type_choice_stops_the_dry_run(self):
        inv=build_inventory(FakeSource(),'s')
        plan={'source_space':{'id':'s','name':'Source'},'selection':{'kind':'space'},
              'target':{'space_mode':'create','space_name':'Destination',
                        'type_mappings':[{'key':'page','type_mode':'rename','type_name':'  '}]},
              'follow_links':False,'files':False}
        with self.assertRaisesRegex(APIError,'Give a name'):
            list(simulate(FakeSource(),inv,plan))
        plan['target']['type_mappings']=[{'key':'page','type_mode':'existing','type_id':''}]
        with self.assertRaisesRegex(APIError,'Choose the Anytwo type'):
            list(simulate(FakeSource(),inv,plan))
        plan['target']['type_mappings']=[{'key':'page','type_mode':'fusionner'}]
        with self.assertRaisesRegex(APIError,'Unknown type destination'):
            list(simulate(FakeSource(),inv,plan))

    def test_a_collection_carries_the_ids_the_screen_needs(self):
        inv=build_inventory(FakeSource(),'s')
        self.assertEqual(summary_inventory(inv)['collections'][0]['item_ids'],['a','b'])

    def test_links_conservative(self):
        self.assertEqual(identify_links({'blocks':[{'target':'z','text':'z'}]}, {'z','a'},'a'),{'z'})
        self.assertEqual(identify_links({'text':'z'}, {'z'},'a'),set())

    def test_mention_tags_are_conservative_links(self):
        text=('The <mention object_id="z">Zeta</mention>, '
              "<mention objectId='a'>Alpha</mention>, "
              'self <mention object_id="self">Me</mention> and '
              'unknown <mention object_id="ghost">Ghost</mention>.')
        self.assertEqual(identify_links({'blocks':[{'type':'paragraph','text':text}]},
                                        {'z','a','self'},'self'), {'z','a'})

    def test_simulation_follows_mentions_only_with_option(self):
        class MentionSource(FakeSource):
            def object_detail(self, sid, oid):
                if oid=='a':
                    return {'blocks':[{'type':'paragraph','text':'See <mention object_id="z">Zeta</mention>'}]}
                return {}
        inv=build_inventory(MentionSource(),'s')
        plan={'source_space':{'id':'s','name':'Source'},'selection':{'kind':'collection','collection_id':'c'},
              'target':{'space_mode':'create','space_name':'Destination','collection_mode':'create','collection_name':'X'},
              'follow_links':False,'files':False}
        result='\n'.join(simulate(MentionSource(),inv,plan))
        self.assertIn('non suivi',result)
        self.assertNotIn('OBJECT: Zeta',result)
        plan['follow_links']=True
        result='\n'.join(simulate(MentionSource(),inv,plan))
        self.assertIn('OBJECT: Zeta',result)

    def test_simulate_without_or_with_links(self):
        inv=build_inventory(FakeSource(),'s')
        plan={'source_space':{'id':'s','name':'Source'},'selection':{'kind':'collection','collection_id':'c'},
              'target':{'space_mode':'create','space_name':'Destination','collection_mode':'create','collection_name':'X'},
              'follow_links':False,'files':False}
        result='\n'.join(simulate(FakeSource(),inv,plan))
        self.assertIn('2 item(s)',result)
        self.assertIn('non suivi',result)
        self.assertNotIn('OBJECT: Zeta',result)
        plan['follow_links']=True
        result='\n'.join(simulate(FakeSource(),inv,plan))
        self.assertIn('OBJECT: Zeta',result)
        self.assertIn('3 object(s)',result)

    def test_invalid_name(self):
        inv=build_inventory(FakeSource(),'s')
        plan={'source_space':{'id':'s'}, 'selection':{'kind':'space'},'target':{'space_name':''}}
        with self.assertRaises(APIError): list(simulate(FakeSource(),inv,plan))

if __name__=='__main__':unittest.main()
