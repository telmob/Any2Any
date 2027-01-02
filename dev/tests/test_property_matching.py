"""Collection-level choices never merge distinct source identities implicitly."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from api_clients import APIError
from property_matching import automatic,compatible,identity,review,suffix,validate
import test_property_names as fixtures


class PropertyMatchingTests(unittest.TestCase):
    def test_compatibility_checks_type_multiplicity_and_relation_scope(self):
        column={'kind':'array','xFormat':{'type':'choice','config':{'multiple':False}}}
        self.assertTrue(compatible('array',{'type':'choice'},column))
        self.assertFalse(compatible('array',{'type':'choice','config':{'multiple':True}},column))
        self.assertFalse(compatible('string',{'type':'text'},column))
        relation={'kind':'array','xFormat':{'type':'relation','relation':{'targetTypes':['project']}}}
        self.assertFalse(compatible('array',{'type':'relation'},relation))
        self.assertTrue(compatible('array',{'type':'relation','relation':{'targetTypes':['project']}},relation))

    def test_validate_rejects_missing_invented_and_many_to_one_choices(self):
        group={'properties':[{'key':key,'candidates':[{'id':'p'}]} for key in ('a','b')]}
        self.assertEqual(validate(group,{'a':'p','b':None}),{'a':'p','b':None})
        for choices in ({'a':'p'},{'a':'wrong','b':None},{'a':'p','b':'p'},{'a':True,'b':None}):
            with self.assertRaises(APIError):validate(group,choices)

    def test_suffix_only_for_collisions_and_never_duplicates_suffix(self):
        self.assertEqual(suffix('Date',[]),'Date')
        self.assertEqual(suffix('Date',[{'name':'date'}]),'Date (Anytype)')
        self.assertEqual(suffix('Date',[{'name':'Date'},{'name':'Date (Anytype)'},{'name':'Date (Anytype 2)'}]),'Date (Anytype 3)')

    def test_automatic_reuse_only_for_an_uncontested_single_candidate(self):
        group={'properties':[{'key':'a','candidates':[{'id':'p'}]},{'key':'b','candidates':[{'id':'p'}]},
                             {'key':'c','candidates':[{'id':'q'}]},{'key':'d','candidates':[{'id':'r'},{'id':'s'}]},
                             {'key':'e','candidates':[]},{'key':'f','candidates':[{'id':'t'}],'locked':True}]}
        self.assertEqual(automatic(group),{'a':None,'b':None,'c':'q','d':None,'e':None})

    def test_one_pass_per_collection_includes_empty_hidden_and_unmatched_properties(self):
        engine=SimpleNamespace(existing_collections={'c'},_property_choices={},
            plan={'target':{'collection_id':'c','collection_name':'Existing'}},mapping={'a':'target-a','b':'target-b'},
            property_owner={'a':'c','b':'c'},collection_documents={},col_cache={},inv={'types':[]},
            target=object(),dest_sid='dest',_column_ids={},check=lambda:None,
            type_defs={'page':[{'key':'due','name':'Date','format':'date'},
                               {'key':'empty','name':'Hidden empty','format':'text'},
                               {'key':'files','name':'Files','format':'files'}]})
        entries={key:{'id':key,'type':'page'} for key in ('a','b')}
        docs={key:{'properties':{'due':'2026-01-01'},'property_internal_keys':{'due':'due'}} for key in entries}
        columns=[{'id':'date-target','name':'Date','kind':'datetime','xFormat':{'type':'date'}}]
        with patch('anytwo_backend.list_columns',return_value=columns) as listing:
            review(engine,entries,docs,{'a':['c'],'b':['c']},{})
        listing.assert_called_once()
        # The file property never reaches the pass; the empty one is created.
        self.assertEqual(engine._property_choices,{'c':{'due':'date-target','empty':None}})

    def test_new_collection_reads_nothing_in_the_destination(self):
        with patch('anytwo_backend.list_columns',side_effect=AssertionError('No destination reads')):
            review(SimpleNamespace(existing_collections=set()),{},{},{},{})

    def test_chosen_target_is_reused_and_declined_target_gets_suffix(self):
        fixture=fixtures.PropertyNamesTests();engine=fixture.engine()
        original={'id':'original','name':'Date','kind':'datetime','xFormat':{'type':'date'}}
        rows=[deepcopy(original)];listing,creation=fixture.store(rows)
        engine._property_choices={'c':{'a':'original','b':None,'c':None}}
        with listing,creation:
            a,_=engine.property('c','Date','date','2026-01-01',set(),{},source_key='a')
            b,_=engine.property('c','Date','date','2026-01-01',set(),{},source_key='b')
            c,_=engine.property('c','Date','date','2026-01-01',set(),{},source_key='c')
        self.assertEqual(a,'original');self.assertEqual(len({a,b,c}),3)
        self.assertEqual([row['name'] for row in rows],['Date','Date (Anytype)','Date (Anytype 2)'])
        self.assertEqual(rows[0],original)

    def test_target_changed_after_review_is_never_reused_or_replaced(self):
        fixture=fixtures.PropertyNamesTests();engine=fixture.engine();engine._property_choices={'c':{'a':'original'}}
        rows=[{'id':'original','name':'Date','kind':'string','xFormat':{'type':'text'}}]
        listing,creation=fixture.store(rows)
        with listing,creation:
            with self.assertRaises(APIError):engine.property('c','Date','date','2026-01-01',set(),{},source_key='a')
        self.assertEqual(len(rows),1)
