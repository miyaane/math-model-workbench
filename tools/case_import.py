"""Transactional directory/ZIP import. No research is inferred from filenames."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOOL_FILES = ['initialize_case.py', 'case_import.py', 'workbench.py', 'paper_quality.py',
              'paper_pages.py', 'paper_plan.py', 'paper_style.py', 'workflow_checks.py',
              'compile_paper.py', 'doctor.py', 'plot_style.py', 'README.md']
RESERVED = re.compile(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', re.I)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def linked(path):
    return path.is_symlink() or getattr(path, 'is_junction', lambda: False)()


def check_name(name):
    if (not isinstance(name, str) or not name or name in ('.', '..') or
            re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or name.endswith((' ', '.')) or
            RESERVED.match(name)):
        raise ValueError('Invalid Windows-compatible file/directory name')


def atomic_json(path, data):
    fd, name = tempfile.mkstemp(prefix='.workbench-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(name, path)
    finally:
        if Path(name).exists():
            Path(name).unlink()


def zip_members(archive, max_files, max_bytes):
    members, ignored, seen, sizes = [], [], {}, 0
    for info in archive.infolist():
        name = info.orig_filename
        if ('\x00' in name or '\\' in name or name.startswith('/') or
                any(p in ('', '.', '..') for p in name.rstrip('/').split('/'))):
            raise ValueError(f'Unsafe ZIP path: {name!r}')
        path = PurePosixPath(name.rstrip('/'))
        for part in path.parts:
            check_name(part)
        kind = stat.S_IFMT(info.external_attr >> 16)
        if info.flag_bits & 1 or kind not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ValueError('Encrypted or linked/special ZIP member is unsupported')
        key = path.as_posix().casefold()
        if key in seen:
            raise ValueError('Duplicate/case-colliding ZIP path')
        seen[key] = info.is_dir()
        sizes += info.file_size
        if len(seen) > max_files or sizes > max_bytes:
            raise ValueError('ZIP exceeds entry/unpacked-size limits')
        if '__MACOSX' in path.parts or path.name in ('.DS_Store', 'Thumbs.db'):
            ignored.append(dict(member=name, reason='platform metadata; retained in raw ZIP'))
        else:
            members.append((info, path))
    for key in seen:
        for parent in PurePosixPath(key).parents:
            if str(parent) in seen and not seen[str(parent)]:
                raise ValueError('ZIP file/directory conflict')
    if not any(not info.is_dir() for info, _ in members):
        raise ValueError('No usable problem materials in ZIP')
    return members, ignored


def initialize_case(source, name, workspace=None, *, activate=False, framework=None,
                    max_files=10000, max_bytes=2 * 1024 ** 3):
    workspace = Path(ROOT if workspace is None else workspace).resolve()
    source = Path(source).absolute()
    framework = Path(framework or workspace).resolve()
    check_name(name)
    if max_files < 1 or max_bytes < 1:
        raise ValueError('Import limits must be positive')
    if any(linked(p) for p in [source, *source.parents]):
        raise ValueError('Input links require explicit source review')
    source = source.resolve()
    case_root = workspace / 'cases'
    if linked(case_root) or linked(workspace / 'workspace.json'):
        raise ValueError('Case root/workspace pointer must not be links')
    dest = case_root / name
    if dest.exists() or linked(dest):
        raise ValueError('Case already exists; nothing overwritten')
    is_zip = source.is_file() and source.suffix.lower() == '.zip'
    if not source.is_dir() and not is_zip:
        raise ValueError('Source must be a directory or ZIP file')
    if source.is_dir() and dest.is_relative_to(source):
        raise ValueError('Source cannot contain destination')
    required = ['AGENTS.md', 'WORKFLOW.md', 'paper_requirements.json',
                'templates/results_guide.md', 'templates/problem.md'] + ['tools/' + n for n in TOOL_FILES]
    if any(not (framework / n).is_file() for n in required):
        raise ValueError('Generic framework incomplete; no case created')
    pointer = dict(schema_version=1)
    if activate and (workspace / 'workspace.json').exists():
        pointer = json.loads((workspace / 'workspace.json').read_text(encoding='utf-8-sig'))
        if not isinstance(pointer, dict) or pointer.get('schema_version') != 1:
            raise ValueError('Invalid existing workspace pointer')
    inputs = []
    if source.is_dir():
        for folder, dirs, files in os.walk(source, followlinks=False):
            for child in dirs + files:
                item = Path(folder) / child
                check_name(child)
                if linked(item):
                    raise ValueError('Input links require explicit source review')
                if item.is_file():
                    inputs.append(item)
        if not inputs or len(inputs) > max_files or sum(p.stat().st_size for p in inputs) > max_bytes:
            raise ValueError('Empty source or import size/count limit exceeded')
    elif source.stat().st_size > max_bytes:
        raise ValueError('Archive exceeds size limit')
    case_root.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.import-', dir=case_root))
    renamed = False
    try:
        for folder in ['00_inputs', '01_problem/source_extract', '01_problem/handoffs', '02_models',
                       '03_code', '04_experiments', '05_figures', '06_paper/latex',
                       '06_paper/checks', '07_delivery', 'tools']:
            (stage / folder).mkdir(parents=True, exist_ok=True)
        for file in ['AGENTS.md', 'WORKFLOW.md', 'paper_requirements.json']:
            shutil.copy2(framework / file, stage / file)
        shutil.copytree(framework / 'templates', stage / 'templates')
        for file in TOOL_FILES:
            shutil.copy2(framework / 'tools' / file, stage / 'tools' / file)
        (stage / 'README.md').write_text('# 新题工作区\n\n先读AGENTS、competition、STATUS、WORKFLOW及00_inputs。逐问同步研究与LaTeX写作，不继承旧题结论。\n', encoding='utf-8')
        (stage / 'competition.md').write_text('# 比赛配置\n\n比赛全名、年份、题号、语言、截止时间及时区：待核实。版式与AI规则待核；资料见00_inputs。\n', encoding='utf-8')
        (stage / 'STATUS.md').write_text('# 当前状态\n\n资料已导入，尚未核对赛题及规则。下一步核对清单、逐问拆解、审计及文献/GitHub调研；无研究结果或活动论文。\n', encoding='utf-8')
        shutil.copy2(framework / 'templates/problem.md', stage / '01_problem/problem.md')
        shutil.copy2(framework / 'templates/results_guide.md', stage / '04_experiments/RESULTS_GUIDE.md')
        for file, obj in [('results_manifest.json', dict(schema_version=1, runs=[])),
                          ('adopted_results.json', dict(schema_version=1, results_manifest='04_experiments/results_manifest.json', selections={}, products={}))]:
            atomic_json(stage / '04_experiments' / file, obj)
        inventory, ignored = [], []

        def record(origin, copy, original_hash=None):
            hashed = digest(copy)
            if original_hash is not None and original_hash != hashed:
                raise ValueError('Copied input hash differs')
            inventory.append(dict(source=str(origin), copy=copy.relative_to(stage).as_posix(),
                                  bytes=copy.stat().st_size, sha256=hashed))

        if is_zip:
            raw = stage / '00_inputs/_archives' / source.name
            raw.parent.mkdir()
            shutil.copy2(source, raw)
            record(source, raw, digest(source))
            with zipfile.ZipFile(raw) as archive:
                members, ignored = zip_members(archive, max_files, max_bytes)
                total = 0
                for info, rel in members:
                    output = stage / '00_inputs' / source.stem / str(rel)
                    if info.is_dir():
                        output.mkdir(parents=True, exist_ok=True)
                        continue
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(info) as src, output.open('xb') as dst:
                        while chunk := src.read(1024 * 1024):
                            total += len(chunk)
                            if total > max_bytes:
                                raise ValueError('Actual extracted size exceeds limit')
                            dst.write(chunk)
                    record(f'{source}!/{info.filename}', output)
        else:
            for item in inputs:
                output = stage / '00_inputs' / source.name / item.relative_to(source)
                output.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, output)
                record(item, output, digest(item))
        atomic_json(stage / '01_problem/input_inventory.json', inventory)
        atomic_json(stage / '01_problem/import_report.json', dict(schema_version=1, ignored=ignored,
                    source_type='zip' if is_zip else 'directory', max_files=max_files, max_bytes=max_bytes,
                    scope='Import integrity only; rules and scientific content remain unverified'))
        stage.rename(dest)
        renamed = True
        if activate:
            atomic_json(workspace / 'workspace.json', dict(pointer,
                        active_case=dest.relative_to(workspace).as_posix(), stage='inputs_imported_unverified'))
        return dest
    except BaseException as exc:
        owned = dest if renamed else stage
        if owned.resolve().is_relative_to(case_root.resolve()) and not linked(owned):
            def remove_readonly(action, path, error):
                item = Path(path)
                if not isinstance(error, PermissionError) or linked(item) or not item.resolve().is_relative_to(owned.resolve()):
                    raise error
                item.chmod(stat.S_IRUSR | stat.S_IWUSR)
                action(path)
            shutil.rmtree(owned, onexc=remove_readonly)
        if isinstance(exc, (zipfile.BadZipFile, NotImplementedError, RuntimeError)):
            raise ValueError(f'ZIP import failed: {exc}') from exc
        raise


def main(workspace=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--activate', action='store_true')
    parser.add_argument('--max-files', type=int, default=10000)
    parser.add_argument('--max-bytes', type=int, default=2 * 1024 ** 3)
    args = parser.parse_args()
    try:
        print(initialize_case(args.source, args.name, workspace=workspace, activate=args.activate,
                              max_files=args.max_files, max_bytes=args.max_bytes))
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
        parser.exit(2, f'ERROR: {exc}\n')
