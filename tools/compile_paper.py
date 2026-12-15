"""Build in a fresh directory. Compilation is not scientific or visual approval."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ENGINES = {'xelatex': '-xelatex', 'lualatex': '-lualatex', 'pdflatex': '-pdf'}


def parse_log(text):
    patterns = {
        'latex_error': r'[^\n]*(?:LaTeX Error:|Package \w+ Error:|Emergency stop|Fatal error occurred|Undefined control sequence)[^\n]*',
        'overfull': r'Overfull \\[hv]box[^\n]*',
        'underfull': r'Underfull \\[hv]box[^\n]*',
        'undefined_reference': r'[^\n]*(?:undefined references|Reference .+ undefined)[^\n]*',
        'undefined_citation': r'[^\n]*(?:undefined citations|Citation .+ undefined)[^\n]*',
        'missing_character': r'Missing character:[^\n]*',
        'font_warning': r'[^\n]*(?:LaTeX Font Warning:|Font shape .+ (?:undefined|not available)|(?:fontspec|unicode-math)\s+(?:Warning|Error):|font .+not found|Some font shapes were not available)[^\n]*',
        'rerun': r'[^\n]*(?:Rerun to get|Please \(re\)run Biber)[^\n]*',
    }
    result = []
    for category, pattern in patterns.items():
        for match in re.finditer(pattern, text, re.I):
            result.append(dict(category=category, text=match.group().strip(),
                               log_line=text.count('\n', 0, match.start()) + 1,
                               pdf_page=None))
    return result


def pdf_info(path):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    try:
        pdf = PdfReader(path)
    except PyPdfError as exc:
        raise ValueError(f'Unreadable newly generated PDF: {exc}') from exc
    fonts = set()
    for page in pdf.pages:
        resources = page.get('/Resources')
        resources = resources.get_object() if resources else {}
        font_map = resources.get('/Font', {})
        if hasattr(font_map, 'get_object'):
            font_map = font_map.get_object()
        for font in font_map.values():
            font = font.get_object()
            fonts.add(str(font.get('/BaseFont', 'unknown')))
    return dict(total_pages=len(pdf.pages), fonts=sorted(fonts))


def compile_paper(root, main=None, *, engine=None, timeout=180, promote=True):
    from paper_plan import active_main
    root = Path(root).resolve()
    source = active_main(root, main)
    if source.suffix.lower() != '.tex' or source.name.startswith('-'):
        raise ValueError('Expected a .tex source with a non-option filename')
    text = source.read_text(encoding='utf-8-sig')
    magic = re.search(r'^\s*%\s*!\s*TeX\s+program\s*=\s*([\w-]+)', text, re.I | re.M)
    engine = engine or (magic[1].lower() if magic else 'xelatex')
    if engine not in ENGINES:
        raise ValueError('Unsupported compiler; choose xelatex, lualatex or pdflatex explicitly')
    latexmk = shutil.which('latexmk')
    if not latexmk or not shutil.which(engine):
        raise ValueError(f'Missing latexmk or {engine}; no build performed')
    if timeout <= 0:
        raise ValueError('Timeout must be positive')
    builds = root / '06_paper/checks/builds'
    if not builds.resolve().is_relative_to(root):
        raise ValueError('Build directory outside project')
    builds.mkdir(parents=True, exist_ok=True)
    build = Path(tempfile.mkdtemp(prefix='compile-', dir=builds)).resolve()
    command = [latexmk, '-norc', '-g', ENGINES[engine], '-interaction=nonstopmode',
               '-halt-on-error', '-file-line-error', '-latexoption=-no-shell-escape',
               '-outdir=' + build.as_posix(), source.name]
    report = dict(schema_version=1, workflow_check_type='paper_compile',
                  recorded_at=datetime.now(timezone.utc).isoformat(), main=str(source),
                  source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(), engine=engine,
                  command=command, cwd=str(source.parent), build=str(build), status='failed',
                  compile_succeeded=False, promoted=False, pdf=None, warnings=[],
                  quality_approved=False, scope='Compilation, log and PDF metadata only; body boundaries, fonts by character, scientific evidence and visual layout require review.')
    try:
        run = subprocess.run(command, cwd=source.parent, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=timeout)
        stdout, code = run.stdout, run.returncode
    except subprocess.TimeoutExpired as exc:
        stdout, code = exc.stdout or b'', None
        report['failure'] = 'timeout'
    except OSError as exc:
        stdout, code = str(exc).encode(), None
        report['failure'] = 'compiler_launch_failed'
    (build / 'console.txt').write_bytes(stdout)
    report['returncode'] = code
    log = build / (source.stem + '.log')
    log_text = log.read_bytes().decode('utf-8', errors='replace') if log.exists() else ''
    report['log'] = str(log) if log.exists() else None
    report['warnings'] = parse_log(log_text)
    report['errors'] = [x for x in report['warnings'] if x['category'] == 'latex_error']
    report['warnings'] = [x for x in report['warnings'] if x['category'] != 'latex_error']
    pdf = build / source.with_suffix('.pdf').name
    if code == 0 and pdf.exists():
        try:
            report.update(pdf_info(pdf))
            if report['total_pages'] < 1:
                raise ValueError('Empty PDF')
            report.update(compile_succeeded=True, pdf=str(pdf),
                          pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                          status='compiled_with_warnings' if report['warnings'] else 'compiled')
            if promote:
                target = source.with_suffix('.pdf')
                if target.is_symlink():
                    raise ValueError('Canonical PDF must not be a link')
                # An interrupted copy cannot destroy an existing canonical PDF.
                temp = build / 'publish.pdf'
                shutil.copy2(pdf, temp)
                temp.replace(target)
                report['promoted'] = True
                report['canonical_pdf'] = str(target)
        except (OSError, ValueError) as exc:
            report.update(status='failed', failure=str(exc), compile_succeeded=False, pdf=None)
    elif code == 0:
        report['failure'] = 'compiler_returned_success_without_new_pdf'
    (build / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    report['report_file'] = str(build / 'report.json')
    return report
