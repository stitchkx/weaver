"""Verify wheel packaging includes avatar/brand subdirectories and excludes doubao."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


class WheelPackageDataTests(unittest.TestCase):
    def test_wheel_includes_avatars_and_brands_and_excludes_doubao(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, '-m', 'pip', 'wheel', str(ROOT), '--no-deps', '--no-build-isolation', '-w', tmp],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f'pip wheel failed:\n{proc.stdout}\n{proc.stderr}')
            wheels = list(Path(tmp).glob('*.whl'))
            self.assertEqual(len(wheels), 1, wheels)
            with zipfile.ZipFile(wheels[0]) as zf:
                names = set(zf.namelist())

            expected_avatars = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / 'web/avatars/ai-girls').glob('*.webp'))
            expected_brands = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / 'web/brands').glob('*.svg'))
            self.assertTrue(expected_avatars)
            self.assertTrue(expected_brands)
            self.assertIn('web/avatars/ai-girls/CREDITS.md', names)
            self.assertIn('web/brands/CREDITS.md', names)
            for item in expected_avatars + expected_brands:
                self.assertIn(item, names, f'Missing from wheel: {item}')
            self.assertFalse(any('doubao' in n.lower() for n in names), 'doubao asset must not be packaged')


if __name__ == '__main__':
    unittest.main()
