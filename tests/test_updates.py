import unittest
from server.updates import release_notice


def release(version):
    return {'tag_name': 'v' + version, 'draft': False, 'prerelease': False,
            'assets': [{'name': f'agent-roundtable-{version}-windows-x64.zip', 'state': 'uploaded'}]}


class UpdateTests(unittest.TestCase):
    def test_newer_downloadable_release(self):
        result = release_notice(release('0.10.0'), '0.9.0')
        self.assertEqual(result['version'], '0.10.0')
        self.assertTrue(result['url'].endswith('/releases/tag/v0.10.0'))

    def test_desktop_release_asset(self):
        candidate = release('0.2.0')
        candidate['assets'][0]['name'] = 'agent-roundtable-0.2.0-windows-x64-desktop.zip'
        self.assertEqual(release_notice(candidate, '0.1.0')['version'], '0.2.0')

    def test_weaver_release_asset(self):
        for name in ('weaver-0.1.1-windows-x64-desktop.zip', 'weaver-0.1.1-windows-x64.zip'):
            candidate = release('0.1.1')
            candidate['assets'][0]['name'] = name
            with self.subTest(asset=name):
                self.assertEqual(release_notice(candidate, '0.1.0')['version'], '0.1.1')

    def test_equal_and_older(self):
        for version in ['0.1.0', '0.0.9']:
            self.assertIsNone(release_notice(release(version), '0.1.0'))

    def test_unpublished_or_missing_download(self):
        for change in [{'draft': True}, {'prerelease': True}, {'assets': []}, {'tag_name': 'invalid'},
                       {'assets': [{'name': [], 'state': 'uploaded'}]}]:
            self.assertIsNone(release_notice(release('0.2.0') | change, '0.1.0'))
