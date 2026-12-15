"""Tests for the local loopback WebView2/Edge desktop server and security controls."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import desk_core as core
import desktop_server as srv


class DesktopServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        src = self.root / 'raw_case'
        src.mkdir()
        (src / 'problem.txt').write_text('Synthetic test problem', encoding='utf-8')
        self.folder = core.initialize_case(src, 'demo-case', self.root, activate=True, framework=core.ROOT)
        self.app = srv.WorkbenchApp(root=self.root, framework=core.ROOT)
        self.server, self.token, self.shutdown_flag = srv.create_server(self.app)
        self.port = self.server.server_address[1]
        self.base = f'http://127.0.0.1:{self.port}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def _req(self, path, method='GET', body=None, token=None):
        headers = {}
        if token is not None:
            headers['X-MW-Token'] = token
        data = None
        if body is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(body).encode('utf-8')
        req = Request(self.base + path, data=data, headers=headers, method=method)
        return urlopen(req, timeout=5)

    def test_root_requires_valid_token_and_serves_assets(self):
        with self.assertRaises(HTTPError) as ctx:
            self._req('/')
        self.assertEqual(ctx.exception.code, 403)

        with self._req(f'/?token={self.token}') as resp:
            html = resp.read().decode('utf-8')
            self.assertIn('数学建模工作台', html)
            self.assertIn(self.token, html)

        with self._req('/assets/app.css') as resp:
            css = resp.read().decode('utf-8')
            self.assertIn('--accent', css)

        with self._req('/assets/app.js') as resp:
            js = resp.read().decode('utf-8')
            self.assertIn('X-MW-Token', js)

    def test_api_state_and_stage_selection(self):
        with self.assertRaises(HTTPError) as ctx:
            self._req('/api/state')
        self.assertEqual(ctx.exception.code, 403)

        with self._req('/api/state', token=self.token) as resp:
            snap = json.loads(resp.read().decode('utf-8'))
            self.assertEqual(snap['active_case'], 'demo-case')
            self.assertEqual(len(snap['stages']), 11)
            self.assertEqual(snap['step_index'], 0)

        with self._req('/api/stage/select', method='POST', body={'index': 3}, token=self.token) as resp:
            snap = json.loads(resp.read().decode('utf-8'))
            self.assertEqual(snap['step_index'], 3)

    def test_blocking_approval_roundtrip(self):
        outcome = {}

        def waiter():
            outcome['approved'] = self.app.request_approval('确认修改', '+line', '确认', is_diff=True)

        t = threading.Thread(target=waiter, daemon=True)
        t.start()
        import time
        for _ in range(50):
            if self.app.pending_approval:
                break
            time.sleep(0.02)
        self.assertIsNotNone(self.app.pending_approval)
        req_id = self.app.pending_approval['id']
        with self._req('/api/approval/resolve', method='POST', body={'id': req_id, 'approved': True}, token=self.token) as resp:
            self.assertTrue(json.loads(resp.read().decode('utf-8'))['ok'])
        t.join(timeout=2)
        self.assertTrue(outcome.get('approved'))


if __name__ == '__main__':
    unittest.main()
