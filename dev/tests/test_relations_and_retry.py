"""Relation restrictions, junk columns of the record, and the retry on silence."""
import unittest
from unittest.mock import Mock, patch

import anytwo_backend
import api_clients
from api_clients import APIError
from migration import Engine, internal_record_property


class InternalRecordPropertyTests(unittest.TestCase):
    def test_the_settings_of_the_record_are_not_user_columns(self):
        for key in ('discussion_id', 'discussionId', 'is_favorite', 'isFavorite',
                    'chat_id', 'has_chat'):
            self.assertTrue(internal_record_property(key), key)

    def test_a_user_column_is_still_a_user_column(self):
        for key in ('favorito', 'area', 'prioridade', 'rating'):
            self.assertFalse(internal_record_property(key), key)


class RelationTargetTests(unittest.TestCase):
    def engine(self, row=None, collections=None, collection_xkeys=None, type_xkeys=None):
        engine = Mock()
        engine.mirror_row.return_value = dict(row or {})
        engine.col_cache = dict(collections or {})
        engine.destination_collection_xkey = lambda cid: (collection_xkeys or {}).get(cid, '')
        engine.destination_type_xkey = lambda handle: (type_xkeys or {}).get(handle, '')
        return engine

    def target(self, engine, key):
        return Engine.relation_target(engine, key)

    def test_the_mirrored_type_is_named_by_its_xkey(self):
        engine = self.engine(row={'id': 'destination-type-1', 'xkey': 'area_83f4f2b'})
        self.assertEqual(self.target(engine, 'area'), 'area_83f4f2b')

    def test_a_row_without_an_xkey_is_read_from_the_destination(self):
        engine = self.engine(row={'id': 'destination-type-1'}, type_xkeys={'destination-type-1': 'task'})
        self.assertEqual(self.target(engine, 'task'), 'task')

    def test_a_type_imported_as_pages_falls_back_to_its_collection(self):
        engine = self.engine(collections={'type:area': 'destination-collection-1'},
                             collection_xkeys={'destination-collection-1': 'area'})
        self.assertEqual(self.target(engine, 'area'), 'area')

    def test_a_source_type_with_neither_gives_no_handle(self):
        self.assertEqual(self.target(self.engine(), 'area'), '')

    def test_the_identifier_of_a_collection_is_never_the_handle(self):
        # The client resolves a restriction by xKey: an identifier written
        # there silenced the picker instead of restricting it.
        engine = self.engine(collections={'type:area': 'destination-collection-1'})
        self.assertEqual(self.target(engine, 'area'), '')


class RetryReasonTests(unittest.TestCase):
    def test_an_answered_error_is_never_asked_again(self):
        self.assertEqual(api_clients.retry_reason(APIError('gone', 410), 'GET'), '')

    def test_a_request_that_never_left_may_be_repeated_whatever_it_was(self):
        refused = APIError('Connection failed', not_sent=True)
        self.assertTrue(api_clients.retry_reason(refused, 'POST'))

    def test_silence_is_repeatable_for_a_read_only(self):
        silence = APIError('Connection failed: timed out')
        self.assertTrue(api_clients.retry_reason(silence, 'GET'))
        self.assertFalse(api_clients.retry_reason(silence, 'POST'))

    def test_a_write_the_caller_calls_one_outcome_is_repeatable(self):
        silence = APIError('Connection failed: timed out')
        self.assertTrue(api_clients.retry_reason(silence, 'PUT', retry_writes=True))


class LocalRetryTests(unittest.TestCase):
    def attempts(self, failures, **kwargs):
        calls = []

        def once(port, path, **kw):
            calls.append(kw.get('method', 'GET'))
            if len(calls) <= failures:
                raise APIError('Connection failed: timed out')
            return {'served': len(calls)}

        with patch('api_clients.local_once', side_effect=once), patch('time.sleep'):
            try:
                answer = api_clients.local_get(31009, '/v1/spaces', **kwargs)
            except APIError as exc:
                answer = exc
        return answer, calls

    def test_a_read_is_asked_again_after_a_silence(self):
        answer, calls = self.attempts(2)
        self.assertEqual(answer, {'served': 3})
        self.assertEqual(len(calls), 3)

    def test_a_write_is_not_repeated_on_a_silence(self):
        answer, calls = self.attempts(1, method='POST', body={})
        self.assertIsInstance(answer, APIError)
        self.assertEqual(len(calls), 1)

    def test_a_write_the_caller_vouches_for_is_repeated(self):
        answer, calls = self.attempts(1, method='PUT', body={}, retry_writes=True)
        self.assertEqual(answer, {'served': 2})

    def test_silence_that_lasts_is_raised_and_not_hidden(self):
        answer, calls = self.attempts(9)
        self.assertIsInstance(answer, APIError)
        self.assertEqual(len(calls), api_clients.LOCAL_ATTEMPTS)

    def test_a_probe_keeps_its_single_attempt(self):
        answer, calls = self.attempts(1, attempts=1)
        self.assertIsInstance(answer, APIError)
        self.assertEqual(len(calls), 1)

    def test_the_body_of_a_page_is_written_again_after_a_silence(self):
        seen = []

        def write(api, path, body, **kw):
            seen.append(kw.get('retry_writes'))
            return {}

        with patch('anytwo_backend.target_write', side_effect=write):
            anytwo_backend.set_markdown(Mock(port=1), 'd', 'o', '# Hi')
        self.assertEqual(seen, [True])


if __name__ == '__main__':
    unittest.main()
