import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import agent_loop as agent
import desktop


class AgentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / 'cases' / 'a'
        self.folder.mkdir(parents=True)
        self.app = app = desktop.Desktop.__new__(desktop.Desktop)
        app.folder = self.folder
        app.title = list(agent.core.stages())[0]
        app.history = []
        app.log = None
        app.status = Mock()
        app.show = lambda *args: None
        app.agent_cfg = ('http://localhost', 'test', '')
        app.session = agent.Session(self.folder, app.title, 'test', [], app.history)
        app.session.auto = True
        app.job = lambda label, work, done: done(work())

    def test_repair(self):
        path = '03_code/model.py'
        commands = [
            dict(action='write', path=path, content='print(missing)'),
            dict(action='run', path=path),
            dict(action='replace', path=path, old='missing', new='6*7'),
            dict(action='run', path=path),
            dict(action='write', path='06_paper/latex/results.tex', content='42'),
            dict(action='finish', answer='修复完成')]
        with patch.object(agent.core, 'chat', side_effect=list(map(json.dumps, commands))) as chat:
            self.app.next_call()
            self.assertIn('NameError', chat.call_args_list[2].args[-1][-1]['content'])
            self.assertIn('42', chat.call_args_list[4].args[-1][-1]['content'])
        self.assertEqual((self.folder / '06_paper/latex/results.tex').read_text(), '42')
        self.assertEqual(agent.core.load_json(agent.history_path(self.folder))[-1]['content'], '修复完成')
        self.assertFalse(agent.history_path(self.folder.parent / 'b').exists())

    def test_stop(self):
        self.app.stop_agent()
        self.app.receive_action('{"action":"write","path":"STATUS.md","content":"bad"}')
        self.assertFalse((self.folder / 'STATUS.md').exists())
        self.assertIsNone(self.app.session)

    def test_change(self):
        self.app.session.pending.append('只读')
        with patch.object(agent.core, 'chat', return_value='{"action":"finish","answer":"ok"}') as chat:
            self.app.receive_action('{"action":"write","path":"STATUS.md","content":"bad"}')
            self.assertIn('只读', chat.call_args.args[-1][-1]['content'])
        self.assertFalse((self.folder / 'STATUS.md').exists())

    def test_originals(self):
        for path in ['../escape.md','00_inputs/file.txt','tools/workbench.py']:
            with self.assertRaises(ValueError):
                agent.prepare(self.folder, dict(action='write', path=path, content='bad'))
        with self.assertRaises(ValueError):
            agent.execute(self.folder, dict(action='shell', command='unknown'))


    def test_limit(self):
        error = agent.HTTPError('https://api.github.com', 403, 'limited', {}, None)
        with patch.object(agent, 'build_opener') as client:
            client.return_value.open.side_effect = error
            self.assertEqual(agent.search('github', 'test')['unavailable'], 'github')
