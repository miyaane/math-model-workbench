"""Compiler boundary tests: do not mistake stale PDFs or logs for new success."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pypdf import PdfWriter
import compile_paper as cp


class CompileTests(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).parent / '.test_tmp'
        base.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.main = self.root / '06_paper/latex/main.tex'
        self.main.parent.mkdir(parents=True)
        self.main.write_text(r'\documentclass{article}\begin{document}Synthetic\end{document}')
        self.pdf = self.main.with_suffix('.pdf')
        self.pdf.write_bytes(b'existing accepted PDF sentinel')

    def test_log_categories_and_no_invented_page(self):
        log = "Overfull \\hbox (4.0pt too wide) in paragraph at lines 10--12\nLaTeX Warning: Reference `a' on page 3 undefined.\nMissing character: There is no x!"
        warnings = cp.parse_log(log)
        self.assertEqual({w['category'] for w in warnings}, {'overfull', 'undefined_reference', 'missing_character'})
        self.assertTrue(all(w['pdf_page'] is None for w in warnings))

    def test_failure_keeps_previous_pdf_and_reports_no_new_pdf(self):
        with patch.object(cp.shutil, 'which', return_value='synthetic-tool'), patch.object(cp.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, b'failed')):
            report = cp.compile_paper(self.root)
        self.assertFalse(report['compile_succeeded'])
        self.assertIsNone(report['pdf'])
        self.assertEqual(self.pdf.read_bytes(), b'existing accepted PDF sentinel')

    def test_size_substitution_and_underfull_are_not_silent(self):
        log = ("Underfull \\hbox (badness 1132) in paragraph at lines 421--422\n"
               "LaTeX Font Warning: Font shape `OMX/cmex/m/n' in size <10.53937> not available\n"
               "(Font) size <10.95> substituted on input line 453.\n"
               "LaTeX Font Warning: Size substitutions with differences\n")
        warnings = cp.parse_log(log)
        self.assertEqual([w['category'] for w in warnings].count('font_warning'), 2)
        self.assertEqual([w['category'] for w in warnings].count('underfull'), 1)
        self.assertTrue(all(w['pdf_page'] is None for w in warnings))

    def test_timeout_keeps_previous_pdf(self):
        with patch.object(cp.shutil, 'which', return_value='synthetic-tool'), patch.object(cp.subprocess, 'run', side_effect=subprocess.TimeoutExpired('mock', 1)):
            report = cp.compile_paper(self.root, timeout=1)
        self.assertEqual(report['failure'], 'timeout')
        self.assertEqual(self.pdf.read_bytes(), b'existing accepted PDF sentinel')

    def test_fresh_pdf_promoted_without_quality_approval(self):
        def build(command, **kwargs):
            out = Path(next(x.split('=', 1)[1] for x in command if x.startswith('-outdir=')))
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            with (out / 'main.pdf').open('wb') as handle:
                writer.write(handle)
            (out / 'main.log').write_text('Overfull \\hbox (2pt too wide)')
            return subprocess.CompletedProcess(command, 0, b'new build')
        with patch.object(cp.shutil, 'which', return_value='synthetic-tool'), patch.object(cp.subprocess, 'run', side_effect=build):
            report = cp.compile_paper(self.root)
        self.assertTrue(report['compile_succeeded'])
        self.assertTrue(report['promoted'])
        self.assertFalse(report['quality_approved'])
        self.assertEqual(report['status'], 'compiled_with_warnings')
        self.assertEqual(self.pdf.read_bytes(), Path(report['pdf']).read_bytes())
        self.assertFalse((self.root / '06_paper/checks/body_pages.json').exists())

    def test_zero_exit_without_pdf_is_failure(self):
        with patch.object(cp.shutil, 'which', return_value='synthetic-tool'), patch.object(cp.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'no PDF')):
            report = cp.compile_paper(self.root)
        self.assertEqual(report['failure'], 'compiler_returned_success_without_new_pdf')
        self.assertFalse(report['compile_succeeded'])

    def test_magic_engine_and_invalid_source_selection(self):
        self.main.write_text('% !TeX program = unsupported\nSynthetic')
        with self.assertRaises(ValueError):
            cp.compile_paper(self.root)
        with self.assertRaises(ValueError):
            cp.compile_paper(self.root, '../outside.tex')


if __name__ == '__main__':
    unittest.main()
