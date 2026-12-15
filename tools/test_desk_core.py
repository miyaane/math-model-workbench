import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from zipfile import ZipFile

import desk_core as d


class DeskTests(unittest.TestCase):
    def setUp(self):
        base = d.ROOT / 'tools/.test_tmp'
        base.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'WORKFLOW.md').write_bytes((d.ROOT / 'WORKFLOW.md').read_bytes())
        self.folder = self.root / 'cases/a'
        self.folder.mkdir(parents=True)

    def test_switch(self):
        (self.root / 'cases/b').mkdir()
        d.activate('a', 6, self.root)
        d.activate('b', 1, self.root)
        data = d.load_json(self.root / 'workspace.json')
        self.assertEqual(data['desktop_steps'], {'a': 6, 'b': 1})
        self.assertEqual(data['active_case'], 'cases/b')
        with self.assertRaises(ValueError):
            d.activate('b', 11, self.root)

    def test_limits(self):
        for name in ('00_inputs/test.md', '../hi.md', '03_code/../foo.py', '03_code/.env',
                     r'C:\foo.md', 'tools/test.py', 'AGENTS.md', '03_code/con.py', '06_paper/file.exe'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                d.scoped(self.folder, name, True)

    def test_edit(self):
        rel = '01_problem/summary.md'
        d.apply_edit(self.folder, rel, None, '初稿')
        with self.assertRaises(ValueError):
            d.apply_edit(self.folder, rel, None, '过期')
        self.assertEqual(d.excerpt(self.folder, rel), '初稿')
        self.assertIsNone(d.proposal('<<<FILE 01_problem/test.md>>>\nincomplete'))

    def test_transport(self):
        for base in ('http://example.com', 'https://user:pass@example.com', 'file:///x'):
            with self.assertRaises(ValueError):
                d.chat(base, 'model', 'fake', [])

    def test_round_trip(self):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                calls.append((self.path, self.headers.get('Authorization'),
                              json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
                if self.path.startswith('/redirect'):
                    self.send_response(307)
                    self.send_header('Location', '/v1/chat/completions')
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                msg = '<<<FILE 03_code/run.py>>>\nprint(42)\n<<<END>>>'
                self.wfile.write(json.dumps({'choices': [{'message': {'content': msg}}]}).encode())

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = 'http://127.0.0.1:' + str(server.server_port)
        (self.folder / 'STATUS.md').write_text('仅选这一份', encoding='utf8')
        (self.folder / 'competition.md').write_text('UNSELECTED_CASE_CONTENT', encoding='utf8')
        payload = d.messages(self.folder, list(d.stages())[4], '小试', ['STATUS.md'])
        answer = d.chat(base + '/v1/', 'local', 'fake', payload)
        self.assertEqual(calls[0][:2], ('/v1/chat/completions', 'Bearer fake'))
        self.assertNotIn('UNSELECTED_CASE_CONTENT', str(calls))
        self.assertIn('仅选这一份', str(calls))
        with self.assertRaises(ValueError):
            d.chat(base + '/redirect', 'local', 'fake', payload)
        self.assertEqual(len(calls), 2)
        name, body = d.proposal(answer)
        self.assertFalse((self.folder / name).exists())
        d.apply_edit(self.folder, name, None, body)
        self.assertIn('42', d.run_local(self.folder, '运行脚本', name))
        config = self.folder / 'pack.json'
        config.write_text(json.dumps({'packages': {'code': [name]}}))
        dest = Path(d.bundle(self.folder, config).splitlines()[0])
        with ZipFile(dest / 'code.zip') as z:
            self.assertEqual(set(z.namelist()), {name, 'MANIFEST.json'})
            self.assertEqual(z.read(name).decode(), body)

