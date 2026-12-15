"""Synthetic archives test integrity, path rejection and activation rollback."""
import json
from pathlib import Path
import shutil
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import contextlib
import io
import workbench

import case_import as ci


class ImportTests(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).parent / '.test_tmp'
        base.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name) / 'work'
        self.ws.mkdir()
        for name in ['AGENTS.md', 'WORKFLOW.md', 'paper_requirements.json']:
            shutil.copy2(ci.ROOT / name, self.ws / name)
        shutil.copytree(ci.ROOT / 'templates', self.ws / 'templates')
        (self.ws / 'tools').mkdir()
        for name in ci.TOOL_FILES:
            shutil.copy2(ci.ROOT / 'tools' / name, self.ws / 'tools' / name)
        self.pointer = self.ws / 'workspace.json'
        self.pointer.write_text('{"schema_version":1,"active_case":"."}', encoding='utf-8')
        self.zip = Path(self.tmp.name) / 'new.zip'

    def make(self, entries):
        with zipfile.ZipFile(self.zip, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, content in entries:
                archive.writestr(name, content)

    def test_zip_raw_preserved_hashes_and_explicit_activation(self):
        self.pointer.write_text('{"schema_version":1,"active_case":".","custom":"preserve"}', encoding='utf-8')
        self.make([('nested/problem.txt', 'new material'), ('资料/赛题.txt', '合成资料'), ('__MACOSX/._a', 'ignored'), ('.DS_Store', 'ignored')])
        original = self.zip.read_bytes()
        dest = ci.initialize_case(self.zip, 'case', self.ws, activate=True)
        self.assertEqual((dest / '00_inputs/_archives/new.zip').read_bytes(), original)
        self.assertEqual((dest / '00_inputs/new/nested/problem.txt').read_text(), 'new material')
        self.assertFalse((dest / '00_inputs/new/.DS_Store').exists())
        self.assertEqual(len(json.loads((dest / '01_problem/import_report.json').read_text())['ignored']), 2)
        for record in json.loads((dest / '01_problem/input_inventory.json').read_text()):
            self.assertEqual(ci.digest(dest / record['copy']), record['sha256'])
        pointer = json.loads(self.pointer.read_text())
        self.assertEqual(pointer['active_case'], 'cases/case')
        self.assertEqual(pointer['stage'], 'inputs_imported_unverified')
        self.assertEqual(pointer['custom'], 'preserve')
        self.assertEqual((dest / '00_inputs/new/资料/赛题.txt').read_text(encoding='utf-8'), '合成资料')
        self.assertTrue((dest / '01_problem/problem.md').is_file())
        self.assertFalse((dest / '06_paper/latex/main.tex').exists())

    def test_bad_paths_are_rejected_and_pointer_untouched(self):
        original = self.pointer.read_bytes()
        for name in ['../escape', '/absolute', 'C:/absolute', 'a/../b',
                     'x:stream', 'CON.txt', 'bad./a', 'bad /a', 'a//b']:
            with self.subTest(name=name):
                self.make([(name, 'x')])
                with self.assertRaises(ValueError):
                    ci.initialize_case(self.zip, 'case', self.ws, activate=True)
                self.assertFalse((self.ws / 'cases/case').exists())
                self.assertEqual(self.pointer.read_bytes(), original)

    def test_collisions_and_resource_limits(self):
        for entries in [[('A.txt', 'a'), ('a.txt', 'b')], [('x', 'a'), ('x/y', 'b')]]:
            self.make(entries)
            with self.assertRaises(ValueError):
                ci.initialize_case(self.zip, 'case', self.ws)
        self.make([('a', 'a' * 500)])
        with self.assertRaises(ValueError):
            ci.initialize_case(self.zip, 'case', self.ws, max_bytes=200)
        self.make([('a', 'a'), ('b', 'b')])
        with self.assertRaises(ValueError):
            ci.initialize_case(self.zip, 'case', self.ws, max_files=1)
        self.assertEqual(list((self.ws / 'cases').iterdir()), [])

    def test_archive_link_rejected(self):
        info = zipfile.ZipInfo('link')
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.make([(info, '../target')])
        with self.assertRaises(ValueError):
            ci.initialize_case(self.zip, 'case', self.ws)

    def test_raw_backslash_path_rejected(self):
        # ZipInfo on Windows normalizes backslashes when writing, so mutate both
        # stored headers without changing their byte lengths to test a real bad ZIP.
        self.make([('a/b', 'x')])
        self.zip.write_bytes(self.zip.read_bytes().replace(b'a/b', b'a\\b'))
        with self.assertRaises(ValueError):
            ci.initialize_case(self.zip, 'case', self.ws)

    def test_corrupt_archive_rolled_back(self):
        self.zip.write_bytes(b'not a ZIP')
        with self.assertRaises(ValueError):
            ci.initialize_case(self.zip, 'case', self.ws)
        self.assertEqual(list((self.ws / 'cases').iterdir()), [])

    def test_activation_failure_removes_only_new_case(self):
        self.make([('problem.txt', 'new')])
        (self.ws / 'cases').mkdir()
        old = self.ws / 'cases/old'
        old.mkdir()
        (old / 'keep.txt').write_text('keep')
        original = self.pointer.read_bytes()
        real = ci.atomic_json

        def fail_pointer(path, data):
            if path == self.pointer:
                raise OSError('synthetic activation failure')
            real(path, data)

        with patch.object(ci, 'atomic_json', side_effect=fail_pointer):
            with self.assertRaises(OSError):
                ci.initialize_case(self.zip, 'case', self.ws, activate=True)
        self.assertEqual(self.pointer.read_bytes(), original)
        self.assertEqual((old / 'keep.txt').read_text(), 'keep')
        self.assertEqual(list((self.ws / 'cases').iterdir()), [old])

    def test_cli_init_can_replace_stale_selection_only_when_explicit(self):
        self.make([('problem.txt', 'new')])
        self.pointer.write_text('{"schema_version":1,"active_case":"cases/missing"}')
        args = ['workbench.py', 'init', '--source', str(self.zip), '--name', 'cli', '--activate']
        with patch.object(workbench, 'ROOT', self.ws), patch('sys.argv', args), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(workbench.main_cli(), 0)
        self.assertEqual(json.loads(self.pointer.read_text())['active_case'], 'cases/cli')

    def test_readonly_raw_archive_does_not_prevent_failure_rollback(self):
        self.make([('problem.txt', 'new')])
        self.zip.chmod(stat.S_IRUSR)
        real = ci.atomic_json

        def fail_pointer(path, data):
            if path == self.pointer:
                raise OSError('synthetic pointer failure')
            real(path, data)

        with patch.object(ci, 'atomic_json', side_effect=fail_pointer):
            with self.assertRaises(OSError):
                ci.initialize_case(self.zip, 'case', self.ws, activate=True)
        self.assertEqual(list((self.ws / 'cases').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
