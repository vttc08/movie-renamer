"""Regression tests for configuration loading outside the script directory."""
import os
import runpy
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class MovieConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.checkout = root / 'checkout'
        self.checkout.mkdir()
        self.other_dir = root / 'other'
        self.other_dir.mkdir()
        self.script = self.checkout / 'moviefunc.py'
        self.script.write_bytes((ROOT / 'moviefunc.py').read_bytes())
        self.config = self.checkout / 'conf.ini'

        original_cwd = Path.cwd()
        self.addCleanup(os.chdir, original_cwd)

        # These dependencies are not used during configuration loading.
        modules = {name: types.ModuleType(name) for name in
                   ('requests', 'ffmpeg', 'dotenv', 'filedate', 'colorama')}
        modules['dotenv'].load_dotenv = lambda: None
        for attr in ('Fore', 'Back', 'Style'):
            setattr(modules['colorama'], attr, object())
        for patcher in (patch.dict(sys.modules, modules),
                        patch.object(sys, 'argv', [str(self.script), '/mnt/data/movie'])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_loads_repository_config_from_any_working_directory(self):
        self.config.write_bytes((ROOT / 'conf.ini').read_bytes())
        # A same-named file in the CWD must not override the real config.
        (self.other_dir / 'conf.ini').write_text('[Wrong Section]\n', encoding='utf-8')
        for cwd in (self.checkout, self.other_dir):
            with self.subTest(cwd=cwd):
                os.chdir(cwd)
                result = runpy.run_path(str(self.script))
                self.assertEqual(result['config_path'], self.config.resolve())
                self.assertIn('Movie Naming', result['config'])
                self.assertTrue(result['small_name'])

    def test_missing_config_reports_the_script_relative_path(self):
        os.chdir(self.other_dir)
        with self.assertRaises(FileNotFoundError) as error:
            runpy.run_path(str(self.script))
        self.assertEqual(Path(error.exception.filename), self.config.resolve())

    def test_missing_section_reports_the_file_and_section(self):
        self.config.write_text('[Wrong Section]\n', encoding='utf-8')
        os.chdir(self.other_dir)
        with self.assertRaisesRegex(ValueError, r'Missing \[Movie Naming\] section') as error:
            runpy.run_path(str(self.script))
        self.assertIn(str(self.config.resolve()), str(error.exception))


if __name__ == '__main__':
    unittest.main()
