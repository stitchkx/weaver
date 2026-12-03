import unittest
from unittest.mock import MagicMock

from server.work_search import search_files


class WorkSearchTests(unittest.TestCase):
    def test_local_search_keeps_relative_paths_and_line_numbers(self):
        files = MagicMock()
        files.list_files.return_value = ['notes.txt', 'unreadable.pdf']
        files.read.side_effect = [{'text': '星期一\nReport: 施工完成'}, ValueError()]
        result = search_files(files, 'report')
        self.assertEqual(result['matches'], [{'path': 'notes.txt', 'line': 2, 'snippet': 'Report: 施工完成'}])
        self.assertEqual(result['skipped'], 1)
        self.assertFalse(result['truncated'])

    def test_results_and_query_are_bounded(self):
        files = MagicMock()
        files.list_files.return_value = ['repeat.md']
        files.read.return_value = {'text': 'needle\n' * 150}
        result = search_files(files, 'needle')
        self.assertEqual(len(result['matches']), 80)
        self.assertTrue(result['truncated'])
        for query in ('', ' ' * 5, 'a' * 161, None):
            with self.assertRaises(ValueError):
                search_files(files, query)
