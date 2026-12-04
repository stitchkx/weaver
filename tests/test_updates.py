import unittest
from server.updates import release_notice


def windows_notice(candidate, current):
    return release_notice(candidate, current, system="win32", machine="amd64")


def release(version):
    return {'tag_name': 'v' + version, 'draft': False, 'prerelease': False,
            'assets': [{'name': f'agent-roundtable-{version}-windows-x64.zip', 'state': 'uploaded'}]}


class UpdateTests(unittest.TestCase):
    def test_newer_downloadable_release(self):
        result = windows_notice(release('0.10.0'), '0.9.0')
        self.assertEqual(result['version'], '0.10.0')
        self.assertTrue(result['url'].endswith('/releases/tag/v0.10.0'))

    def test_desktop_release_asset(self):
        candidate = release('0.2.0')
        candidate['assets'][0]['name'] = 'agent-roundtable-0.2.0-windows-x64-desktop.zip'
        self.assertEqual(windows_notice(candidate, '0.1.0')['version'], '0.2.0')

    def test_weaver_release_asset(self):
        for name in ('weaver-0.1.1-windows-x64-desktop.zip', 'weaver-0.1.1-windows-x64.zip'):
            candidate = release('0.1.1')
            candidate['assets'][0]['name'] = name
            with self.subTest(asset=name):
                self.assertEqual(windows_notice(candidate, '0.1.0')['version'], '0.1.1')

    def test_equal_and_older(self):
        for version in ['0.1.0', '0.0.9']:
            self.assertIsNone(windows_notice(release(version), '0.1.0'))

    def test_unpublished_or_missing_download(self):
        for change in [{'draft': True}, {'prerelease': True}, {'assets': []}, {'tag_name': 'invalid'},
                       {'assets': [{'name': [], 'state': 'uploaded'}]}]:
            self.assertIsNone(windows_notice(release('0.2.0') | change, '0.1.0'))

    def test_browser_asset_matches_os_and_architecture(self):
        candidate = release('0.1.3')
        for system, os_name, machine, arch in (
            ('linux', 'linux', 'aarch64', 'arm64'), ('darwin', 'macos', 'x86_64', 'x64'),
        ):
            with self.subTest(system=system, machine=machine):
                candidate['assets'][0]['name'] = f'weaver-0.1.3-{os_name}-{arch}-browser.tar.gz'
                self.assertEqual(release_notice(candidate, '0.1.2', system=system, machine=machine)['version'], '0.1.3')
                self.assertIsNone(windows_notice(candidate, '0.1.2'))
                self.assertIsNone(release_notice(candidate, '0.1.2', system=system, machine='i686'))
                candidate['assets'][0]['name'] = 'weaver-0.1.3-windows-x64-desktop.zip'
                self.assertIsNone(release_notice(candidate, '0.1.2', system=system, machine=machine))
