import json
import tempfile
import unittest
from pathlib import Path

from server.desktop import (
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    WINDOW_STATE_FILE,
    load_window_state,
    save_window_state,
)


class WindowStateTests(unittest.TestCase):
    def test_missing_and_corrupt_file_return_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(
                load_window_state(root, screens=[(0, 0, 1920, 1080)]),
                {'width': DEFAULT_WIDTH, 'height': DEFAULT_HEIGHT, 'x': None, 'y': None, 'maximized': False},
            )
            (root / WINDOW_STATE_FILE).write_text('{not valid json', encoding='utf-8')
            self.assertEqual(
                load_window_state(root, screens=[(0, 0, 1920, 1080)]),
                {'width': DEFAULT_WIDTH, 'height': DEFAULT_HEIGHT, 'x': None, 'y': None, 'maximized': False},
            )
            (root / WINDOW_STATE_FILE).write_text(json.dumps({'width': 100, 'height': 100}), encoding='utf-8')
            self.assertEqual(
                load_window_state(root, screens=[(0, 0, 1920, 1080)]),
                {'width': DEFAULT_WIDTH, 'height': DEFAULT_HEIGHT, 'x': None, 'y': None, 'maximized': False},
            )

    def test_roundtrip_and_offscreen_position_resets_to_center(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            screens = [(0, 0, 1920, 1080)]
            save_window_state(root, {'width': 1440, 'height': 900, 'x': 120, 'y': 80, 'maximized': True})
            self.assertTrue((root / WINDOW_STATE_FILE).exists())
            self.assertFalse((root / 'appearance.json').exists())
            self.assertEqual(
                load_window_state(root, screens=screens),
                {'width': 1440, 'height': 900, 'x': 120, 'y': 80, 'maximized': True},
            )
            save_window_state(root, {'width': 1200, 'height': 800, 'x': 3500, 'y': 200, 'maximized': False})
            loaded = load_window_state(root, screens=screens)
            self.assertEqual(loaded['width'], 1200)
            self.assertEqual(loaded['height'], 800)
            self.assertIsNone(loaded['x'])
            self.assertIsNone(loaded['y'])
            self.assertFalse(loaded['maximized'])


if __name__ == '__main__':
    unittest.main()
