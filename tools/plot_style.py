"""Optional scientific plotting defaults. Evidence and final visual review remain external."""
import json
from pathlib import Path
import tempfile
import warnings
import logging

_STYLE = None
PALETTES = {
    'colorblind': ['#0072B2', '#D55E00', '#009E73', '#CC79A7', '#E69F00', '#56B4E9'],
    'muted': ['#4477AA', '#EE6677', '#228833', '#AA3377', '#CCBB44', '#66CCEE'],
}


def get_palette(name='colorblind'):
    if name not in PALETTES:
        raise ValueError('Unknown palette: ' + name)
    return list(PALETTES[name])


def set_paper_style(lang='zh'):
    global _STYLE
    if lang not in ('zh', 'en'):
        raise ValueError('Language must be zh or en')
    import matplotlib as mpl
    from matplotlib import font_manager
    fonts = ['Times New Roman'] + (['SimSun'] if lang == 'zh' else [])
    paths = {n: font_manager.findfont(n, fallback_to_default=False) for n in fonts}
    mpl.rcParams.update({
        'font.family': fonts, 'font.size': 10, 'axes.titlesize': 11,
        'axes.labelsize': 10, 'xtick.labelsize': 9, 'ytick.labelsize': 9,
        'axes.spines.top': False, 'axes.spines.right': False,
        'axes.prop_cycle': mpl.cycler(color=get_palette()),
        'xtick.direction': 'out', 'ytick.direction': 'out', 'grid.alpha': .18,
        'pdf.fonttype': 42, 'ps.fonttype': 42, 'savefig.dpi': 300,
        'mathtext.fontset': 'custom', 'mathtext.rm': 'Times New Roman',
        'mathtext.it': 'Times New Roman:italic', 'mathtext.bf': 'Times New Roman:bold',
        'mathtext.sf': 'Times New Roman', 'mathtext.tt': 'Times New Roman',
        'mathtext.cal': 'STIXGeneral', 'mathtext.fallback': 'stix',
    })
    _STYLE = dict(language=lang, text_fonts=paths, math_symbols='STIX fallback; inspect actual PDF',
                  matplotlib=mpl.__version__, scope='Style only; no scientific or visual approval')
    return dict(_STYLE)


def save_fig(path, fig=None, *, dpi=300, evidence=None):
    if _STYLE is None:
        raise ValueError('Call set_paper_style first; fonts must be checked')
    import matplotlib.pyplot as plt
    path = Path(path)
    if path.suffix.lower() != '.pdf' or dpi <= 0:
        raise ValueError('Provide a .pdf path and positive DPI')
    files = [path, path.with_suffix('.png'), path.with_suffix('.figure.json')]
    if any(p.exists() or p.is_symlink() for p in files):
        raise ValueError('Refusing to overwrite figure outputs')
    path.parent.mkdir(parents=True, exist_ok=True)
    fig = fig if fig is not None else plt.gcf()
    metadata = dict(_STYLE, evidence=evidence, evidence_verified=False,
                    visual_reviewed=False, dpi=dpi, pdf=str(files[0]), png=str(files[1]))
    with tempfile.TemporaryDirectory(prefix='.figure-', dir=path.parent) as tmp:
        pdf, png, record = [Path(tmp) / p.name for p in files]
        messages = []

        class Capture(logging.Handler):
            def emit(self, record):
                messages.append(record.getMessage())

        logger = logging.getLogger('matplotlib')
        handler = Capture()
        logger.addHandler(handler)
        try:
            with warnings.catch_warnings(record=True) as captured:
                warnings.simplefilter('always')
                fig.savefig(pdf, bbox_inches='tight')
                fig.savefig(png, dpi=dpi, bbox_inches='tight')
            messages.extend(str(item.message) for item in captured)
        finally:
            logger.removeHandler(handler)
        if any('glyph' in m.lower() and any(x in m.lower() for x in ['missing', 'does not have', 'dummy']) for m in messages):
            raise ValueError('Missing glyphs in rendered figure. Split Chinese and mathtext objects or use a verified TeX backend. No outputs published.')
        metadata['render_warnings'] = sorted(set(messages))
        record.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        for source, target in zip([pdf, png, record], files):
            source.replace(target)
    return metadata
