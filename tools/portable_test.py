"""Exercise the installed desktop and child interpreter without touching user cases."""
import json
import tempfile
from pathlib import Path
import sys
import tkinter as tk
import traceback

try:
    import desktop
    import desk_core as core
    import pypdf
    import openpyxl
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        desktop.ROOT = root
        src = root / 'inputs'
        src.mkdir()
        (src / 'test.txt').write_text('hello')
        folder = core.initialize_case(src, 'demo', root, activate=True, framework=core.ROOT)
        win = tk.Tk()
        win.withdraw()
        app = desktop.Desktop(win)
        win.update()
        assert app.folder == folder and len(app.sections) == 11
        import agent_loop
        change = agent_loop.parse('{"action":"write","path":"01_problem/verify.md","content":"OK"}')
        diff, apply = agent_loop.prepare(folder, change)
        apply()
        assert agent_loop.execute(folder, dict(action='read', path=change['path']))['text'] == 'OK'
        agent_loop.remember(folder, app.history, 'user', 'remember me')
        app.select(False)
        assert app.history[-1]['content'] == 'remember me'
        win.destroy()
        script = '03_code/test.py'
        (folder / script).write_text('import openpyxl, pypdf\nprint(12345)')
        result = core.run_local(folder, '运行脚本', script)
        assert '12345' in result and '退出码 0' in result, result
        config = folder / 'package.json'
        config.write_text(json.dumps({'packages': {'demo': [script]}}))
        assert 'demo' in core.bundle(folder, config)
        report = core.run_local(folder, '环境诊断')
        assert '退出码 0' in report, report
except Exception:
    (Path(__file__).resolve().parents[1] / 'self-test-error.txt').write_text(traceback.format_exc(), encoding='utf8')
    sys.exit(1)
