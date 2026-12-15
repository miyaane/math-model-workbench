"""Read-only environment diagnostics; optional TeX probe uses temporary files."""
import importlib.metadata
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import re

CORE = {'pypdf': 'pypdf', 'openpyxl': 'openpyxl'}
SCIENCE = {'numpy': 'numpy', 'scipy': 'scipy', 'matplotlib': 'matplotlib', 'networkx': 'networkx'}
SKILLS = ['nature-writing', 'nature-polishing', 'nature-figure', 'nature-academic-search',
          'nature-reviewer', 'anti-defensive-writing']


def tool_check(name, binary):
    if not binary:
        return dict(status='missing')
    try:
        run = subprocess.run([binary, '-version' if name == 'latexmk' else '--version'],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15)
        return dict(status='executable' if run.returncode == 0 else 'failed',
                    returncode=run.returncode,
                    detail=run.stdout.decode('utf-8', errors='replace')[:1200])
    except (OSError, subprocess.TimeoutExpired) as exc:
        return dict(status='failed', detail=str(exc))


def package_check(name, module, imports):
    try:
        value = dict(status='metadata_found', version=importlib.metadata.version(name))
        if imports:
            run = subprocess.run([sys.executable, '-I', '-c', 'import ' + module],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
            value['status'] = 'import_ok' if run.returncode == 0 else 'import_failed'
            if run.returncode:
                value['detail'] = run.stderr.decode(errors='replace')[-1000:]
        return value
    except importlib.metadata.PackageNotFoundError:
        return dict(status='missing')
    except (OSError, subprocess.TimeoutExpired) as exc:
        return dict(status='probe_failed', detail=type(exc).__name__)


def tex_probe(root):
    from compile_paper import parse_log, pdf_info
    binary = shutil.which('xelatex')
    if not binary:
        return dict(status='missing_compiler')
    scratch = Path(root).resolve() / 'tools/.test_tmp'
    if not scratch.resolve().is_relative_to(Path(root).resolve()):
        return dict(status='scratch_path_outside_project')
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='font-probe-', dir=scratch) as tmp:
        path = Path(tmp)
        fonts = Path(root) / 'templates/latex/fonts-zh.tex'
        if not fonts.is_file():
            return dict(status='missing_font_template')
        shutil.copy2(fonts, path / 'fonts-zh.tex')
        (path / 'probe.tex').write_text(r'''\documentclass[UTF8,fontset=none]{ctexart}
\input{fonts-zh.tex}
\begin{document}
中文宋体 English 2026. $x+1=\alpha$.
\end{document}
''', encoding='utf-8')
        try:
            run = subprocess.run([binary, '-no-shell-escape', '-interaction=nonstopmode',
                                  '-halt-on-error', 'probe.tex'], cwd=path,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return dict(status='probe_failed', detail=type(exc).__name__)
        log = (path / 'probe.log').read_bytes().decode('utf-8', errors='replace') if (path / 'probe.log').exists() else ''
        result = dict(status='failed', returncode=run.returncode, warnings=parse_log(log),
                      scope='One mixed-language font/math sample, not all templates or PDF text.')
        if run.returncode == 0 and (path / 'probe.pdf').exists():
            result.update(pdf_info(path / 'probe.pdf'))
            result['status'] = 'compiled_with_warnings' if result['warnings'] else 'compiled'
        else:
            result['log_tail'] = log[-2500:]
        return result


def diagnose(root, *, imports=False, compile_tex=False, skills_dir=None):
    root = Path(root).resolve()
    packages = {n: package_check(n, m, imports) for n, m in CORE.items()}
    requirements = root / 'requirements.txt'
    if requirements.is_file():
        for name, expected in re.findall(r'^([\w-]+)==([^\s#]+)', requirements.read_text(encoding='utf-8-sig'), re.M):
            if name in packages:
                packages[name]['expected_version'] = expected
                packages[name]['version_matches'] = packages[name].get('version') == expected
    optional = {n: package_check(n, m, imports) for n, m in SCIENCE.items()}
    skill_root = Path(skills_dir) if skills_dir else Path.home() / '.codex/skills'
    def _skill_check(name):
        try:
            target = skill_root / name / 'SKILL.md'
            return 'file_found_not_executed' if target.is_file() else 'not_found_in_checked_directory'
        except OSError:
            return 'access_denied_or_unreadable'
    skills = {n: dict(status=_skill_check(n)) for n in SKILLS}
    result = dict(schema_version=1, workflow_check_type='environment_doctor', python=sys.version.split()[0],
                  python_supported=sys.version_info >= (3, 12), core_packages=packages,
                  optional_science_packages=optional,
                  tools={n: shutil.which(n) for n in ['xelatex', 'latexmk', 'bibtex', 'biber', 'git']},
                  required_files={n: (root / n).is_file() for n in ['AGENTS.md', 'WORKFLOW.md', 'competition.md', 'STATUS.md']},
                  skills=skills, skills_directory=str(skill_root),
                  tex_probe=tex_probe(root) if compile_tex else dict(status='not_run', reason='Use --compile-tex for a real mixed-font sample'),
                  scope='No installation, network, system mutation or automatic scientific/skill approval.')
    result['core_ready'] = result['python_supported'] and all(result['required_files'].values()) and all(
        p['status'] in ('metadata_found', 'import_ok') and p.get('version_matches') is not False
        for p in packages.values())
    result['tool_probes'] = {n: tool_check(n, binary) if imports else dict(status='not_run')
                             for n, binary in result['tools'].items()}
    return result
