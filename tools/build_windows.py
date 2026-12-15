"""Build the Windows x64 executable from a standard CPython installation."""
import hashlib
from importlib.metadata import distribution
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
base = Path(sys.base_prefix)
out = root / 'dist'
out.mkdir(exist_ok=True)
exe = out / 'MathModelWorkbench.exe'
compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'

with tempfile.TemporaryDirectory(dir=out) as tmp:
    tmp = Path(tmp)
    archive = tmp / 'runtime.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=5) as z:
        for name in ['AGENTS.md','WORKFLOW.md','paper_requirements.json','LICENSE','VERSION',
                     'tools/README.md','requirements.txt']:
            z.write(root / name, name)
        for file in (root / 'tools').glob('*.py'):
            if not file.name.startswith(('test_', 'build_windows')):
                z.write(file, file.relative_to(root))
        for file in (root / 'tools' / 'ui').rglob('*'):
            if file.is_file() and not file.is_symlink():
                z.write(file, file.relative_to(root))
        for file in (root / 'templates').rglob('*'):
            if file.is_file() and not file.is_symlink():
                z.write(file, file.relative_to(root))
        for name in ['python.exe','pythonw.exe','LICENSE.txt','python3.dll',
                     f'python{sys.version_info.major}{sys.version_info.minor}.dll',
                     'vcruntime140.dll','vcruntime140_1.dll']:
            z.write(base / name, 'runtime/' + name)
        for name in ['Lib','DLLs','tcl']:
            for directory, subdirs, files in os.walk(base / name):
                subdirs[:] = [d for d in subdirs if d not in
                              {'test','tests','site-packages','__pycache__','idlelib','ensurepip'}]
                for f in files:
                    if not f.endswith(('.pyc','.pdb')) and not f.startswith('_test'):
                        file = Path(directory) / f
                        z.write(file, 'runtime/' + file.relative_to(base).as_posix())
        for package in ['openpyxl','et_xmlfile','pypdf']:
            dist = distribution(package)
            for f in dist.files:
                if '..' not in f.parts and f.suffix != '.pyc' and f.name != 'direct_url.json':
                    z.write(dist.locate_file(f), 'runtime/Lib/site-packages/' + f.as_posix())
    build = hashlib.file_digest(archive.open('rb'), 'sha256').hexdigest()[:16]
    src = tmp / 'Launcher.cs'
    src.write_text((root / 'tools/Launcher.cs').read_text().replace('BUILDID', build))
    subprocess.run([compiler, '/nologo', '/target:winexe', '/platform:x64',
                    '/r:System.IO.Compression.dll', '/r:System.IO.Compression.FileSystem.dll',
                    '/r:System.Windows.Forms.dll', f'/resource:{archive},payload',
                    f'/out:{exe}', src], check=True)
with exe.open('rb') as stream:
    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
(out / 'SHA256SUMS.txt').write_text(f'{digest}  {exe.name}\n', encoding='ascii')
print(exe, exe.stat().st_size, digest)
