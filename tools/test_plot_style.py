"""Optional plotting checks; core-only environments explicitly skip Matplotlib cases."""
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import os
import plot_style as ps

_CACHE = Path(__file__).parent / '.test_tmp/mplconfig'
_CACHE.mkdir(parents=True, exist_ok=True)
os.environ.setdefault('MPLCONFIGDIR', str(_CACHE.resolve()))


class StyleContractTests(unittest.TestCase):
    def test_invalid_language_and_palette(self):
        with self.assertRaises(ValueError):
            ps.set_paper_style('unknown')
        with self.assertRaises(ValueError):
            ps.get_palette('unknown')


@unittest.skipUnless(find_spec('matplotlib'), 'optional science profile not installed')
class RenderingTests(unittest.TestCase):
    def setUp(self):
        import matplotlib
        matplotlib.use('Agg')
        base = Path(__file__).parent / '.test_tmp'
        base.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.saved = ps._STYLE
        self.addCleanup(setattr, ps, '_STYLE', self.saved)

    def test_missing_required_font_fails_before_style_is_applied(self):
        from matplotlib import font_manager
        with patch.object(font_manager, 'findfont', side_effect=ValueError('missing font')):
            with self.assertRaises(ValueError):
                ps.set_paper_style('zh')

    def test_render_missing_glyph_is_not_published(self):
        import logging
        ps._STYLE = dict(language='en')

        class Figure:
            def savefig(self, path, **kwargs):
                Path(path).write_bytes(b'synthetic bytes')
                logging.getLogger('matplotlib.mathtext').warning("Font does not have a glyph; substituting with a dummy symbol")

        with self.assertRaises(ValueError):
            ps.save_fig(self.root / 'bad.pdf', Figure())
        self.assertEqual(list(self.root.iterdir()), [])

    def test_render_outputs_and_refuse_overwrite(self):
        ps._STYLE = dict(language='en')

        class Figure:
            def savefig(self, path, **kwargs):
                Path(path).write_bytes(b'synthetic figure output')

        path = self.root / 'figure.pdf'
        report = ps.save_fig(path, Figure(), evidence='synthetic test only')
        self.assertFalse(report['evidence_verified'])
        self.assertFalse(report['visual_reviewed'])
        self.assertTrue(path.with_suffix('.png').exists())
        with self.assertRaises(ValueError):
            ps.save_fig(path, Figure())


if __name__ == '__main__':
    unittest.main()
