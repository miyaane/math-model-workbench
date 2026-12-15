"""Local loopback HTTP/JSON bridge for the WebView2/Edge App desktop UI."""
from concurrent.futures import ThreadPoolExecutor
import difflib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, quote_plus, urlsplit
import webbrowser

import agent_loop as agent
import desk_core as core

ROOT = Path(os.environ.get('MW_DESKTOP_HOME', core.ROOT))
UI_DIR = Path(__file__).resolve().parent / 'ui'


def _pick_dialog(kind, initialdir=None, filetypes=None, multiple=False):
    """Open a native Windows file/folder dialog on top of the app window."""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes('-topmost', True)
    except Exception:
        pass
    try:
        kwargs = {}
        if initialdir and Path(initialdir).exists():
            kwargs['initialdir'] = str(initialdir)
        if filetypes:
            kwargs['filetypes'] = filetypes
        if kind == 'folder':
            return filedialog.askdirectory(parent=root, **kwargs) or ''
        if multiple:
            return list(filedialog.askopenfilenames(parent=root, **kwargs) or ())
        return filedialog.askopenfilename(parent=root, **kwargs) or ''
    finally:
        root.destroy()


class WorkbenchApp:
    """Thread-safe controller backing the modern desktop UI."""

    def __init__(self, root=None, framework=None):
        self.root = Path(root) if root is not None else ROOT
        self.framework = Path(framework) if framework is not None else core.ROOT
        self.sections = core.stages(self.framework)
        self.section_titles = list(self.sections.keys())
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(max_workers=2)

        self.folder = None
        self.case_name = ''
        self.step_index = 0
        self.title = self.section_titles[0]
        self.history = []
        self.attachments = []
        self.chat_events = []
        self.local_output = ''
        self.local_exit_code = None
        self.status = '本地就绪'
        self.busy = False
        self.busy_kind = ''

        self.key_host = None
        self.session = None
        self.agent_cfg = None
        self.agent_step = 0
        self.agent_limit = agent.LIMIT

        self.pending_approval = None
        self._approval_event = None
        self._approval_result = False
        self._seq = 0
        self._toasts = []
        self._last_heartbeat = time.monotonic()

        self.refresh_cases(select_active=True)

    # ---------- Helpers ----------
    def _bump(self):
        self._seq += 1

    def toast(self, level, message):
        with self.lock:
            self._bump()
            self._toasts.append({'id': self._seq, 'level': level, 'message': str(message)})
            self._toasts = self._toasts[-12:]

    def add_chat(self, kind, content, **extra):
        with self.lock:
            self._bump()
            entry = {'id': self._seq, 'kind': kind, 'content': str(content), 'ts': time.strftime('%H:%M:%S')}
            entry.update(extra)
            self.chat_events.append(entry)
            self.chat_events = self.chat_events[-200:]

    def set_local(self, text, clear=False):
        with self.lock:
            self._bump()
            if clear:
                self.local_output = text
            else:
                self.local_output = (self.local_output + '\n\n' + text).strip() if self.local_output else text

    def list_cases(self):
        parent = self.root / 'cases'
        if not parent.is_dir():
            return []
        return sorted(
            p.name for p in parent.iterdir()
            if p.is_dir() and not core.linked(p) and not p.name.startswith('.')
        )

    def refresh_cases(self, select_active=False):
        with self.lock:
            names = self.list_cases()
            pointer = self.root / 'workspace.json'
            data = core.load_json(pointer) if pointer.exists() else {}
            active = Path(data.get('active_case', '.')).name
            if select_active:
                target = active if active in names else ''
                self._select_case_locked(target, persist=False)
            self._bump()
            return names

    def _select_case_locked(self, name, persist=True):
        self.history = []
        self.attachments = []
        self.chat_events = []
        self.local_output = ''
        self.case_name = name
        self.folder = core.case_dir(name, self.root) if name else None
        pointer = self.root / 'workspace.json'
        data = core.load_json(pointer) if pointer.exists() else {}
        index = int(data.get('desktop_steps', {}).get(name, 0)) if name else 0
        index = max(0, min(index, len(self.section_titles) - 1))
        self.step_index = index
        self.title = self.section_titles[index]
        if self.folder and persist:
            core.activate(self.folder.name, index, self.root, framework=self.framework)
        if self.folder:
            record = agent.history_path(self.folder)
            if record.exists():
                self.history = core.load_json(record)
                for msg in self.history[-24:]:
                    role = msg.get('role', 'assistant')
                    self.add_chat('user' if role == 'user' else 'assistant', msg.get('content', '')[:4000])
        self._bump()

    def current_folder(self):
        if not self.folder:
            raise ValueError('请先选择或导入案例')
        return self.folder

    # ---------- State Snapshot ----------
    def snapshot(self):
        with self.lock:
            return {
                'seq': self._seq,
                'cases': self.list_cases(),
                'active_case': self.case_name,
                'case_path': str(self.folder) if self.folder else '',
                'stages': [
                    {'index': i, 'title': t, 'body': self.sections[t]}
                    for i, t in enumerate(self.section_titles)
                ],
                'step_index': self.step_index,
                'stage_title': self.title,
                'checks': list(core.CHECKS.keys()),
                'attachments': list(self.attachments),
                'chat': list(self.chat_events),
                'local_output': self.local_output,
                'status': self.status,
                'busy': self.busy,
                'busy_kind': self.busy_kind,
                'agent_running': self.session is not None,
                'agent_step': self.agent_step,
                'agent_limit': self.agent_limit,
                'approval': self.pending_approval,
                'toasts': list(self._toasts),
                'env_defaults': {
                    'base_url': os.getenv('MW_BASE_URL', ''),
                    'model': os.getenv('MW_MODEL', ''),
                    'has_env_key': bool(os.getenv('MW_API_KEY', '')),
                },
            }

    # ---------- Blocking Approval Bridge ----------
    def request_approval(self, title, content, confirm_label, is_diff=False, subtitle=''):
        evt = threading.Event()
        with self.lock:
            self._bump()
            req_id = f'apr-{self._seq}'
            self.pending_approval = {
                'id': req_id,
                'title': title,
                'subtitle': subtitle,
                'content': content,
                'confirm_label': confirm_label,
                'is_diff': is_diff,
            }
            self._approval_event = evt
            self._approval_result = False
        evt.wait()
        with self.lock:
            result = self._approval_result
            self.pending_approval = None
            self._approval_event = None
            self._bump()
            return result

    def resolve_approval(self, req_id, approved):
        with self.lock:
            if not self.pending_approval or self.pending_approval['id'] != req_id:
                return False
            self._approval_result = bool(approved)
            if self._approval_event:
                self._approval_event.set()
            return True

    # ---------- Credentials ----------
    def _validate_credentials(self, base, model, key):
        base = (base or '').strip()
        model = (model or '').strip()
        key = (key or '').strip()
        if not key and os.getenv('MW_API_KEY'):
            key = os.getenv('MW_API_KEY', '').strip()
        if not base or not model:
            raise ValueError('请先在右上角「模型设置」中填写接口根地址和模型 ID')
        if key and self.key_host != base:
            ok = self.request_approval(
                '确认密钥接收方',
                f'即将向以下服务地址发送 API 密钥：\n\n{base}\n\n请确认您信任该服务端点。',
                '信任并继续',
                is_diff=False,
                subtitle='安全确认',
            )
            if not ok:
                raise ValueError('已取消连接')
            self.key_host = base
        return base, model, key

    # ---------- Background Job Helper ----------
    def _run_job(self, label, kind, fn):
        with self.lock:
            if self.busy:
                raise ValueError('请等待当前任务结束')
            self.busy = True
            self.busy_kind = kind
            self.status = label
            self._bump()

        def worker():
            try:
                fn()
            except Exception as exc:
                self.toast('error', str(exc))
            finally:
                with self.lock:
                    self.busy = False
                    self.busy_kind = ''
                    if self.session is None:
                        self.status = '本地就绪'
                    self._bump()

        self.pool.submit(worker)

    # ---------- User Actions ----------
    def select_case(self, name):
        with self.lock:
            if self.busy or self.session is not None:
                raise ValueError('任务运行中无法切换案例')
            self._select_case_locked(name, persist=True)

    def select_stage(self, index):
        with self.lock:
            if self.busy or self.session is not None:
                raise ValueError('任务运行中无法切换阶段')
            index = int(index)
            if not 0 <= index < len(self.section_titles):
                raise ValueError('阶段编号无效')
            self.step_index = index
            self.title = self.section_titles[index]
            if self.folder:
                core.activate(self.folder.name, index, self.root, framework=self.framework)
            self._bump()

    def import_case(self, source_path, name):
        source_path = (source_path or '').strip()
        name = (name or '').strip()
        if not source_path or not name:
            raise ValueError('请提供赛题路径和新案例名称')

        def work():
            folder = core.initialize_case(source_path, name, self.root, activate=True, framework=self.framework)
            with self.lock:
                self._select_case_locked(folder.name, persist=False)
            self.toast('success', f'案例「{folder.name}」导入并激活成功')

        self._run_job('正在导入赛题…', 'import', work)

    def open_case_dir(self):
        folder = self.current_folder()
        os.startfile(folder)

    def open_lookup(self, query):
        q = (query or '').strip()
        if not q:
            raise ValueError('请输入检索关键词')
        term = quote_plus(q)
        for url in ('https://scholar.google.com/scholar?q=', 'https://github.com/search?type=repositories&q='):
            webbrowser.open_new_tab(url + term)

    def add_attachments(self, paths):
        folder = self.current_folder()
        added = []
        for raw in paths:
            p = Path(raw)
            rel = p.relative_to(folder).as_posix() if p.is_absolute() else raw.replace('\\', '/')
            core.scoped(folder, rel)
            added.append(rel)
        with self.lock:
            self.attachments = list(dict.fromkeys(self.attachments + added))
            self._bump()

    def remove_attachment(self, rel):
        with self.lock:
            self.attachments = [x for x in self.attachments if x != rel]
            self._bump()

    def clear_history(self):
        with self.lock:
            if self.busy or self.session is not None:
                raise ValueError('任务运行中无法清空对话')
            if self.folder:
                core.atomic_json(agent.history_path(self.folder), [])
            self.history = []
            self.attachments = []
            self.chat_events = []
            self._bump()
        self.toast('info', '已清空当前案例对话与已选资料')

    def test_connection(self, base, model, key):
        def work():
            cfg = self._validate_credentials(base, model, key)
            reply = core.chat(*cfg, [{'role': 'user', 'content': 'Reply OK'}])
            self.set_local('模型连接测试成功\n' + reply[:400], clear=False)
            self.toast('success', '模型接口连接正常')

        self._run_job('测试模型连接…', 'test', work)

    def run_check(self, action):
        folder = self.current_folder()
        if action not in core.CHECKS:
            raise ValueError('未知本地工具')

        def work():
            out = core.run_local(folder, action)
            self.set_local(out, clear=False)
            self.toast('info', f'已完成：{action}')

        self._run_job(f'运行 {action}…', 'local', work)

    def run_script(self, path_str):
        folder = self.current_folder()
        p = Path(path_str)
        rel = p.relative_to(folder).as_posix() if p.is_absolute() else path_str.replace('\\', '/')
        script_path = core.scoped(folder, rel)

        def work():
            ok = self.request_approval(
                f'确认运行实验脚本 · {rel}',
                f'脚本路径：{script_path}\n\n脚本拥有当前用户权限，可访问本地文件和网络。请确认代码已审查。',
                '确认运行',
                is_diff=False,
                subtitle='本地代码执行确认',
            )
            if not ok:
                self.toast('info', '已取消运行脚本')
                return
            out = core.run_local(folder, '运行脚本', rel)
            self.set_local(out, clear=False)
            self.toast('info', f'脚本执行完成：{rel}')

        self._run_job(f'运行脚本 {rel}…', 'local', work)

    def run_bundle(self, config_path):
        folder = self.current_folder()
        cfg = Path(config_path)

        def work():
            out = core.bundle(folder, cfg)
            self.set_local('交付打包完成\n' + out, clear=False)
            self.toast('success', '交付 ZIP 生成完成')

        self._run_job('生成交付 ZIP…', 'local', work)

    # ---------- Single-turn Send ----------
    def send_once(self, base, model, key, task):
        folder = self.current_folder()
        task = (task or '').strip()
        if not task:
            raise ValueError('请输入任务指令')
        stage_title = self.title
        attachments = list(self.attachments)
        history_tail = list(self.history[-6:])

        def work():
            cfg = self._validate_credentials(base, model, key)
            payload = core.messages(folder, stage_title, task, attachments, history_tail, root=self.framework)
            preview = '\n\n'.join(f"【{m['role']}】\n{m['content']}" for m in payload)
            if not self.request_approval(
                f'预览并发送 · {cfg[1]}',
                preview,
                '发送本次请求',
                is_diff=False,
                subtitle=f'目标接口：{cfg[0]}',
            ):
                return
            self.add_chat('user', task)
            with self.lock:
                self.status = '等待模型响应…'
                self._bump()
            answer = core.chat(*cfg, payload)
            with self.lock:
                agent.remember(folder, self.history, 'user', task)
                agent.remember(folder, self.history, 'assistant', answer)
            self.add_chat('assistant', answer)
            edit = core.proposal(answer)
            if edit:
                rel, content = edit
                path = core.scoped(folder, rel, True)
                original = path.read_bytes() if path.exists() else None
                old = (original or b'').decode('utf-8-sig')
                diff = ''.join(difflib.unified_diff(old.splitlines(True), content.splitlines(True), '原文件', rel))
                if diff and self.request_approval(
                    f'检查文件修改 · {rel}',
                    diff,
                    '写入当前案例',
                    is_diff=True,
                    subtitle='统一差异预览 (Unified Diff)',
                ):
                    core.apply_edit(folder, rel, original, content)
                    self.add_chat('system', f'已保存修改：{rel}')
                    self.toast('success', f'已写入 {rel}')

        self._run_job('准备发送请求…', 'chat', work)

    # ---------- Multi-turn Agent Loop ----------
    def start_agent(self, base, model, key, task, auto=False):
        folder = self.current_folder()
        task = (task or '').strip()
        if not task:
            raise ValueError('请先输入任务')
        stage_title = self.title
        attachments = list(self.attachments)

        def work():
            cfg = self._validate_credentials(base, model, key)
            with self.lock:
                session = agent.Session(folder, stage_title, task, attachments, self.history)
            preview = (
                f'本次最多 {agent.LIMIT} 轮。模型可按需读取案例资料，文件内容和工具输出会发送至 '
                f'{cfg[0]} / {cfg[1]}。公开检索词会发送至 Crossref 或 GitHub。\n'
                + ('本次允许自动写入研究文件、切换阶段和执行脚本。程序有当前用户权限，可访问其他文件和网络。'
                   if auto else '文件修改和本地执行前将逐次弹窗确认。')
                + '\n\n' + '\n\n'.join(m['content'] for m in session.payload())
            )
            if not self.request_approval(
                '连续任务 · 确认资料范围与执行权限',
                preview,
                '启动连续任务',
                is_diff=False,
                subtitle='自动执行已开启' if auto else '逐步确认模式',
            ):
                return
            session.auto = bool(auto)
            with self.lock:
                agent.remember(folder, self.history, 'user', task)
                self.session = session
                self.agent_cfg = cfg
                self.agent_step = 0
                self._bump()
            self.add_chat('user', task, badge='连续任务')
            self._run_agent_loop()

        self._run_job('初始化连续任务…', 'agent', work)

    def add_instruction(self, msg):
        msg = (msg or '').strip()
        if not msg:
            return
        with self.lock:
            if not self.session:
                raise ValueError('当前没有运行中的连续任务')
            self.session.pending.append(msg)
            self._bump()
        self.add_chat('system', f'已加入下一轮指令：{msg}')

    def stop_agent(self):
        with self.lock:
            if self.session:
                self.session.stop = True
                self.status = '等待当前调用结束…'
                self._bump()
            if self._approval_event:
                self._approval_result = False
                self._approval_event.set()

    def _finish_agent(self, msg):
        with self.lock:
            s = self.session
            self.session = None
            self.agent_cfg = None
            self.agent_step = 0
            if s:
                agent.remember(s.folder, self.history, 'assistant', msg)
            self._bump()
        self.add_chat('assistant', msg)

    def _run_agent_loop(self):
        while True:
            s = self.session
            if s is None:
                return
            if s.stop:
                return self._finish_agent('任务已停止。已完成的文件修改保留。')
            s.steer()
            if s.step >= agent.LIMIT:
                return self._finish_agent('达到本次调用上限。可输入“继续上一任务”续接。')
            s.step += 1
            with self.lock:
                self.agent_step = s.step
                self.status = f'模型思考中 ({s.step}/{agent.LIMIT})'
                self._bump()
            payload = s.payload()
            raw = core.chat(*self.agent_cfg, payload)
            if s.stop or s.steer():
                continue
            try:
                obj = agent.parse(raw)
            except ValueError:
                if raw.lstrip().startswith(('{', '`')) and not getattr(s, 'retry', False):
                    s.retry = True
                    s.feedback('未解析出完整 JSON。请缩小本次修改，只发一个合法 JSON。')
                    continue
                return self._finish_agent('模型未按工具协议返回，已暂停。\n\n' + raw)

            action = obj['action']
            if action == 'finish':
                return self._finish_agent(str(obj['answer']))
            s.note('assistant', raw)
            target = str(obj.get('path') or obj.get('query') or obj.get('name', ''))
            label = f'步骤 {s.step} · {action}' + (f' · {target}' if target else '')
            try:
                if action in ('write', 'replace'):
                    diff, apply_fn = agent.prepare(s.folder, obj)
                    if diff and not s.auto:
                        if not self.request_approval(label, diff, '确认修改', is_diff=True, subtitle='文件修改差异'):
                            return self._finish_agent('已取消修改，任务暂停。')
                    if diff:
                        apply_fn()
                    res = '文件已保存' if diff else '文件内容无变化'
                    self.add_chat('tool', res, action=action, target=target, step=s.step)
                    s.feedback(res)
                    continue

                if action == 'next':
                    next_idx = self.step_index + 1
                    if next_idx >= len(self.section_titles):
                        return self._finish_agent('已到达最终阶段，任务暂停。')
                    if not s.auto:
                        if not self.request_approval('核对阶段推进依据', str(obj['evidence']), '进入下一阶段', is_diff=False, subtitle=f'下一阶段：{self.section_titles[next_idx]}'):
                            return self._finish_agent('已停留在当前阶段。')
                    with self.lock:
                        self.step_index = next_idx
                        self.title = self.section_titles[next_idx]
                        core.activate(s.folder.name, next_idx, self.root, framework=self.framework)
                        s.update_stage(self.title)
                        self._bump()
                    res = '进入 ' + self.title
                    self.add_chat('tool', res, action='next', target=self.title, step=s.step)
                    s.feedback(res)
                    continue

                if action in ('run', 'check') and not s.auto:
                    content = label + '\n\n本地执行具有当前用户权限。'
                    if action == 'run':
                        content += '\n\n' + core.scoped(s.folder, obj['path']).read_text(encoding='utf-8-sig')
                    if not self.request_approval('本地执行确认', content, '允许运行', is_diff=False, subtitle=label):
                        return self._finish_agent('已取消执行，任务暂停。')

                if action in ('papers', 'github') and action in s.unavailable:
                    return self._finish_agent('检索服务不可用，重复请求已停止。可追加替代资料后续接。')

                with self.lock:
                    self.status = f'执行 {action} ({s.step}/{agent.LIMIT})'
                    self._bump()
                try:
                    result = agent.execute(s.folder, obj)
                except Exception as exc:
                    result = {'error': str(exc)}
                if isinstance(result, dict) and result.get('unavailable') in ('papers', 'github'):
                    s.unavailable.add(result['unavailable'])
                s.feedback(result)
                preview_text = json.dumps(result, ensure_ascii=False, indent=2) if isinstance(result, (dict, list)) else str(result)
                self.add_chat('tool', preview_text[:1500], action=action, target=target, step=s.step)
            except (KeyError, TypeError, ValueError, OSError) as exc:
                err = {'error': str(exc)}
                s.feedback(err)
                self.add_chat('tool', str(exc), action=action, target=target, step=s.step, is_error=True)


def create_server(app, token=None):
    token = token or secrets.token_urlsafe(32)
    shutdown_flag = {'requested_at': None}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _send_bytes(self, code, data, ctype, extra_headers=None):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            for k, v in (extra_headers or ()):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _cookie_token(self):
            raw = self.headers.get('Cookie', '')
            for part in raw.split(';'):
                k, _, v = part.strip().partition('=')
                if k == 'mw_session':
                    return v
            return ''

        def _send_json(self, code, obj):
            raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            self._send_bytes(code, raw, 'application/json; charset=utf-8')

        def _check_host(self):
            host = (self.headers.get('Host') or '').split(':')[0].lower()
            return host in ('127.0.0.1', 'localhost')

        def _check_token(self):
            return self._check_host() and secrets.compare_digest(self.headers.get('X-MW-Token', ''), token)

        def _read_json(self):
            length = int(self.headers.get('Content-Length', '0') or '0')
            if length > 2_000_000:
                raise ValueError('请求体过大')
            raw = self.rfile.read(length) if length else b'{}'
            return json.loads(raw.decode('utf-8'))

        def do_GET(self):
            if not self._check_host():
                return self._send_bytes(403, b'Forbidden', 'text/plain')
            parsed = urlsplit(self.path)
            path = parsed.path

            if path == '/' or path == '/index.html':
                qs = parse_qs(parsed.query)
                qs_tok = (qs.get('token') or [''])[0]
                ck_tok = self._cookie_token()
                if not (secrets.compare_digest(qs_tok, token) or secrets.compare_digest(ck_tok, token)):
                    return self._send_bytes(403, b'Unauthorized session token', 'text/plain')
                shutdown_flag['requested_at'] = None
                html = (UI_DIR / 'index.html').read_text(encoding='utf-8')
                html = html.replace('__MW_TOKEN__', token)
                cookie = ('Set-Cookie', f'mw_session={token}; Path=/; HttpOnly; SameSite=Strict')
                return self._send_bytes(200, html.encode('utf-8'), 'text/html; charset=utf-8', [cookie])

            if path.startswith('/assets/'):
                rel = path[len('/assets/'):]
                target = (UI_DIR / rel).resolve()
                if not target.is_relative_to(UI_DIR.resolve()) or not target.is_file():
                    return self._send_bytes(404, b'Not Found', 'text/plain')
                ctype, _ = mimetypes.guess_type(str(target))
                return self._send_bytes(200, target.read_bytes(), (ctype or 'application/octet-stream') + '; charset=utf-8')

            if path == '/api/state':
                if not self._check_token():
                    return self._send_json(403, {'error': '无效会话令牌'})
                app._last_heartbeat = time.monotonic()
                shutdown_flag['requested_at'] = None
                return self._send_json(200, app.snapshot())

            return self._send_bytes(404, b'Not Found', 'text/plain')

        def do_POST(self):
            if not self._check_token():
                return self._send_json(403, {'error': '无效会话令牌'})
            app._last_heartbeat = time.monotonic()
            path = urlsplit(self.path).path
            try:
                body = self._read_json()
                if path == '/api/case/select':
                    app.select_case(body.get('name', ''))
                    return self._send_json(200, app.snapshot())
                if path == '/api/stage/select':
                    app.select_stage(body.get('index', 0))
                    return self._send_json(200, app.snapshot())
                if path == '/api/case/import':
                    app.import_case(body.get('source', ''), body.get('name', ''))
                    return self._send_json(200, {'ok': True})
                if path == '/api/case/open':
                    app.open_case_dir()
                    return self._send_json(200, {'ok': True})
                if path == '/api/lookup':
                    app.open_lookup(body.get('query', ''))
                    return self._send_json(200, {'ok': True})
                if path == '/api/attachments/add':
                    app.add_attachments(body.get('paths', []))
                    return self._send_json(200, app.snapshot())
                if path == '/api/attachments/remove':
                    app.remove_attachment(body.get('path', ''))
                    return self._send_json(200, app.snapshot())
                if path == '/api/history/clear':
                    app.clear_history()
                    return self._send_json(200, app.snapshot())
                if path == '/api/model/test':
                    app.test_connection(body.get('base_url'), body.get('model'), body.get('api_key'))
                    return self._send_json(200, {'ok': True})
                if path == '/api/tools/check':
                    app.run_check(body.get('action', ''))
                    return self._send_json(200, {'ok': True})
                if path == '/api/tools/script':
                    app.run_script(body.get('path', ''))
                    return self._send_json(200, {'ok': True})
                if path == '/api/tools/bundle':
                    app.run_bundle(body.get('path', ''))
                    return self._send_json(200, {'ok': True})
                if path == '/api/chat/send':
                    app.send_once(body.get('base_url'), body.get('model'), body.get('api_key'), body.get('task', ''))
                    return self._send_json(200, {'ok': True})
                if path == '/api/agent/start':
                    app.start_agent(
                        body.get('base_url'), body.get('model'), body.get('api_key'),
                        body.get('task', ''), auto=bool(body.get('auto', False)),
                    )
                    return self._send_json(200, {'ok': True})
                if path == '/api/agent/steer':
                    app.add_instruction(body.get('message', ''))
                    return self._send_json(200, {'ok': True})
                if path == '/api/agent/stop':
                    app.stop_agent()
                    return self._send_json(200, {'ok': True})
                if path == '/api/approval/resolve':
                    ok = app.resolve_approval(body.get('id', ''), body.get('approved', False))
                    return self._send_json(200, {'ok': ok})
                if path == '/api/dialog/pick':
                    kind = body.get('kind', 'file')
                    if kind == 'import_folder':
                        res = _pick_dialog('folder')
                        return self._send_json(200, {'path': res, 'suggested_name': Path(res).name if res else ''})
                    if kind == 'import_zip':
                        res = _pick_dialog('file', filetypes=[('ZIP 压缩包', '*.zip')])
                        return self._send_json(200, {'path': res, 'suggested_name': Path(res).stem if res else ''})
                    folder = app.current_folder()
                    if kind == 'attachments':
                        res = _pick_dialog('file', initialdir=folder, multiple=True)
                        if res:
                            app.add_attachments(res)
                        return self._send_json(200, app.snapshot())
                    if kind == 'script':
                        res = _pick_dialog('file', initialdir=folder / '03_code', filetypes=[('Python 脚本', '*.py')])
                        return self._send_json(200, {'path': res})
                    if kind == 'bundle':
                        res = _pick_dialog('file', initialdir=folder / '07_delivery', filetypes=[('JSON 打包清单', '*.json')])
                        return self._send_json(200, {'path': res})
                    raise ValueError('未知弹窗类型')
                if path == '/api/shutdown':
                    shutdown_flag['requested_at'] = time.monotonic()
                    return self._send_json(200, {'ok': True})
                return self._send_json(404, {'error': '接口不存在'})
            except Exception as exc:
                return self._send_json(400, {'error': str(exc)})

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    return server, token, shutdown_flag


def find_edge_browser():
    candidates = [
        Path(os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)')) / 'Microsoft/Edge/Application/msedge.exe',
        Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Microsoft/Edge/Application/msedge.exe',
        Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft/Edge/Application/msedge.exe',
        Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Google/Chrome/Application/chrome.exe',
        Path(os.environ.get('PROGRAMFILES(X86)', r'C:\Program Files (x86)')) / 'Google/Chrome/Application/chrome.exe',
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    for name in ('msedge', 'chrome'):
        found = shutil.which(name)
        if found:
            return found
    return None


def launch_web_desktop(root=None):
    app = WorkbenchApp(root=root or ROOT, framework=core.ROOT)
    server, token, shutdown_flag = create_server(app)
    port = server.server_address[1]
    url = f'http://127.0.0.1:{port}/?token={token}'

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    browser = find_edge_browser()
    if not browser:
        server.shutdown()
        return False

    profile_dir = Path(tempfile.mkdtemp(prefix='mw-edge-'))
    try:
        proc = subprocess.Popen(
            [
                browser,
                f'--app={url}',
                f'--user-data-dir={profile_dir}',
                '--window-size=1280,820',
                '--disable-extensions',
                '--no-first-run',
                '--no-default-browser-check',
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        while True:
            req_at = shutdown_flag['requested_at']
            if req_at is not None and (time.monotonic() - req_at > 1.2):
                break
            if proc.poll() is not None:
                time.sleep(0.5)
                if shutdown_flag['requested_at'] is not None or (time.monotonic() - app._last_heartbeat > 4.0):
                    break
            time.sleep(0.25)
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile_dir, ignore_errors=True)
    return True
