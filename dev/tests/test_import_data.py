from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import server
from import_journal import ImportJournal,source_data

class ImportDataTests(unittest.TestCase):
    def test_scoped_cleanup_removes_all_destinations_of_only_the_selected_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'imports.sqlite3'
            for source,target in [('a','first'),('a','second'),('b','first')]:
                with closing(ImportJournal(path,source,'account')) as journal:
                    journal.bind(target);journal.put('objects','page','target-page')
            source_data(path,'a',delete=True)
            self.assertFalse(source_data(path,'a'));self.assertTrue(source_data(path,'b'))
            with closing(ImportJournal(path,'b','account')) as journal:
                journal.bind('first');self.assertEqual(journal.get('objects','page'),'target-page')

    def test_stored_reads_are_scoped_to_the_source_space(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(server,'CONFIG_DIR',Path(folder)):
            with closing(ImportJournal(Path(folder)/'imports.sqlite3','a','account')) as journal:journal.put('objects','a','target')
            with patch.object(server,'STATE',{'demo':False}):
                self.assertTrue(server.import_data('anytype','a')['concerned'])
                self.assertFalse(server.import_data('anytype','other')['concerned'])
                self.assertTrue(server.import_data('anytype','other')['exists'])
                server.import_data('anytype','other',clear=True)
                self.assertTrue(server.import_data('anytype')['exists'])
                server.import_data('anytype','a',clear=True)
                self.assertFalse(server.import_data('anytype')['exists'])
                with self.assertRaises(ValueError):server.import_data('unknown-source')

    def test_source_chat_widget_links_to_native_chat(self):
        from test_chat_archives import ChatArchiveTests
        engine=ChatArchiveTests().engine(False)
        engine.results={'chat':{'target_id':'native-chat'}}
        engine._source_entries={'chat':{'type':'chat'}}
        engine.source.widgets.return_value=[{'target':'chat','layout':'tree'}]
        engine.dest_sid='target'
        with patch('anytwo_backend.add_overview_widgets',return_value=[]) as add:
            engine.import_widgets({},{})
        self.assertEqual(add.call_args.args[2],[{'source_id':'chat','target_id':'native-chat','kind':'object','layout':'link'}])

