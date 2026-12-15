"""Windows desktop entry point. No network listener or automatic API calls."""
import difflib
import os
import webbrowser
from urllib.parse import quote_plus
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from tkinter.scrolledtext import ScrolledText

import desk_core as core
import agent_loop as agent

ROOT = Path(os.environ.get('MW_DESKTOP_HOME', core.ROOT))


class Desktop:
    def __init__(self, win):
        self.win = win
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.session = None
        self.busy = False
        self.history = []
        self.attachments = []
        self.folder = None
        self.sections = core.stages()
        win.title('数学建模工作台')
        win.geometry('1120x770')
        win.minsize(900, 630)
        win.option_add('*Font', ('Microsoft YaHei UI', 10))
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TButton', padding=(9, 6))
        style.configure('Primary.TButton', foreground='white', background='#00665c')
        style.map('Primary.TButton', background=[('active', '#075447')])
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill='both', expand=True)
        top = ttk.Frame(frame)
        top.pack(fill='x')
        ttk.Label(top, text='数学建模工作台', font=('Microsoft YaHei UI', 16, 'bold')).pack(side='left')
        self.case = ttk.Combobox(top, state='readonly', width=28)
        self.case.pack(side='left', padx=14)
        self.case.bind('<<ComboboxSelected>>', lambda e: self.select())
        self.button(top, '导入文件夹', lambda: self.new(False))
        self.button(top, '导入 ZIP', lambda: self.new(True))
        self.button(top, '打开案例', lambda: os.startfile(self.current()))
        self.status = tk.StringVar(value='本地就绪')
        ttk.Label(top, textvariable=self.status, foreground='#00665c').pack(side='right')
        api = ttk.LabelFrame(frame, text='模型连接  ·  Chat Completions', padding=8)
        api.pack(fill='x', pady=12)
        self.fields = []
        for label, env, size in [('根地址', 'MW_BASE_URL', 31), ('模型 ID', 'MW_MODEL', 16),
                                 ('密钥', 'MW_API_KEY', 16)]:
            ttk.Label(api, text=label).pack(side='left')
            entry = ttk.Entry(api, width=size, show='*' if env == 'MW_API_KEY' else '')
            entry.insert(0, os.getenv(env, ''))
            entry.pack(side='left', fill='x', expand=True, padx=6)
            self.fields.append(entry)
        self.button(api, '测试连接', self.test)
        left = ttk.Frame(frame)
        left.pack(side='left', fill='y', padx=(0, 14))
        ttk.Label(left, text='研究阶段   /   选择后查看验收要求').pack(anchor='w')
        self.steps = tk.Listbox(left, width=35, height=11, relief='flat', exportselection=False,
                                selectbackground='#00665c', activestyle='none')
        for label in self.sections:
            self.steps.insert('end', label)
        self.steps.pack(fill='both', expand=True, pady=6)
        self.steps.bind('<<ListboxSelect>>', lambda e: self.stage())
        self.button(left, '检索论文与 GitHub', self.lookup, False, 'top')
        self.action = ttk.Combobox(left, values=list(core.CHECKS), state='readonly')
        self.action.current(0)
        self.action.pack(fill='x', pady=4)
        self.button(left, '运行本地工具', self.check, True, 'top')
        self.button(left, '选择并运行实验脚本', self.script, False, 'top')
        self.button(left, '按清单生成 ZIP', self.bundle, False, 'top')
        right = ttk.Frame(frame)
        right.pack(side='left', fill='both', expand=True)
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill='both', expand=True)
        self.log, self.guide, self.local = [self.panel(name) for name in ('模型对话', '阶段要求', '本地输出')]
        self.files = tk.StringVar(value='未选附件')
        ttk.Label(right, textvariable=self.files, wraplength=580).pack(anchor='w', pady=4)
        self.task = ScrolledText(right, height=4, wrap='word', relief='flat', padx=8, pady=6)
        self.task.pack(fill='x')
        bar = ttk.Frame(right)
        bar.pack(fill='x', pady=4)
        self.trusted = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text='本次自动写入和执行', variable=self.trusted).pack(side='left')
        ttk.Button(bar, text='停止', command=self.stop_agent).pack(side='right')
        ttk.Button(bar, text='追加指令', command=self.add_instruction).pack(side='right')
        self.button(bar, '连续任务', self.start_agent, True, 'right')
        bottom = ttk.Frame(right)
        bottom.pack(fill='x', pady=(8, 0))
        self.button(bottom, '选择资料', self.pick)
        self.button(bottom, '清空对话与资料', self.clear_history)
        self.button(bottom, '预览并发送', self.send, True, 'right')
        self.refresh()
        self.select(False)

    def button(self, parent, title, fn, primary=False, side='left'):
        def invoke():
            try:
                if self.busy:
                    raise ValueError('请等待当前任务结束')
                fn()
            except Exception as err:
                messagebox.showerror('操作未完成', str(err))
        ttk.Button(parent, text=title, command=invoke,
                   style='Primary.TButton' if primary else 'TButton').pack(
                       side=side, fill='x', padx=2, pady=2)

    def panel(self, title):
        box = ScrolledText(self.tabs, state='disabled', wrap='word', relief='flat', padx=12, pady=10)
        self.tabs.add(box, text=title)
        return box

    def show(self, box, msg, clear=False):
        box.configure(state='normal')
        if clear:
            box.delete('1.0', 'end')
        box.insert('end', msg + '\n\n')
        box.see('1.0' if clear else 'end')
        box.configure(state='disabled')
        self.tabs.select(box)

    def refresh(self):
        parent = ROOT / 'cases'
        names = sorted(p.name for p in parent.iterdir() if p.is_dir() and not core.linked(p)
                       and not p.name.startswith('.')) if parent.is_dir() else []
        self.case.configure(values=names)
        pointer = ROOT / 'workspace.json'
        data = core.load_json(pointer) if pointer.exists() else {}
        active = Path(data.get('active_case', '.')).name
        self.case.set(active if active in names else '')

    def current(self):
        if not self.folder:
            raise ValueError('请先选择或导入案例')
        return self.folder

    def select(self, persist=True):
        if self.busy:
            self.case.set(self.folder.name if self.folder else '')
            return
        self.reset()
        self.trusted.set(False)
        self.show(self.local, '', True)
        self.folder = core.case_dir(self.case.get(), ROOT) if self.case.get() else None
        pointer = ROOT / 'workspace.json'
        data = core.load_json(pointer) if pointer.exists() else {}
        index = data.get('desktop_steps', {}).get(self.case.get(), 0)
        self.steps.selection_clear(0, 'end')
        self.steps.selection_set(index)
        self.stage(persist)
        if self.folder:
            record = agent.history_path(self.folder)
            if record.exists():
                self.history = core.load_json(record)
                if self.history:
                    self.show(self.log, '\n\n'.join(m['content'][:1200] for m in self.history[-16:]))

    def stage(self, persist=True):
        if not self.steps.curselection():
            return
        i = self.steps.curselection()[0]
        self.title = list(self.sections)[i]
        if self.folder and persist:
            core.activate(self.folder.name, i, ROOT, framework=core.ROOT)
        self.show(self.guide, self.title + '\n\n' + self.sections[self.title], True)
        self.task.delete('1.0', 'end')
        self.task.insert('end', f'推进「{self.title}」。依据所选资料，给出可核验的阶段产物和仍需执行的步骤。')

    def reset(self):
        self.history.clear()
        self.attachments.clear()
        self.files.set('未选附件 · 只发送选择的案例资料')
        self.show(self.log, '', True)

    def job(self, label, fn, done):
        self.busy = True
        self.status.set(label)
        self.steps.configure(state='disabled')
        future = self.pool.submit(fn)

        def poll():
            if not future.done():
                self.win.after(100, poll)
                return
            self.busy = False
            self.steps.configure(state='normal')
            self.status.set('本地就绪')
            try:
                done(future.result())
            except Exception as err:
                if self.session:
                    self.end_agent('任务中断 · ' + str(err))
                messagebox.showerror('操作未完成', str(err))
        poll()

    def new(self, archive):
        path = filedialog.askopenfilename(filetypes=[('ZIP', '*.zip')]) if archive else filedialog.askdirectory()
        if path:
            name = simpledialog.askstring('导入案例', '新案例名称')
            if name:
                def done(folder):
                    self.refresh()
                    self.select()
                self.job('正在导入', lambda: core.initialize_case(path, name, ROOT, activate=True, framework=core.ROOT), done)

    def lookup(self):
        query = simpledialog.askstring('公开检索', '输入公开关键词，将在浏览器打开 Google Scholar 和 GitHub')
        if query and query.strip():
            term = quote_plus(query.strip())
            for url in ('https://scholar.google.com/scholar?q=', 'https://github.com/search?type=repositories&q='):
                webbrowser.open_new_tab(url + term)

    def check(self):
        folder, action = self.current(), self.action.get()
        self.job('工具运行中', lambda: core.run_local(folder, action), lambda s: self.show(self.local, s))

    def script(self):
        folder = self.current()
        src = filedialog.askopenfilename(initialdir=folder / '03_code', filetypes=[('Python', '*.py')])
        if src and messagebox.askyesno('确认本地执行', f'{src}\n脚本拥有当前用户权限，可访问文件和网络。仅运行已审查的可信代码。'):
            rel = Path(src).relative_to(folder).as_posix()
            self.job('实验运行中', lambda: core.run_local(folder, '运行脚本', rel), lambda s: self.show(self.local, s))

    def bundle(self):
        folder = self.current()
        src = filedialog.askopenfilename(initialdir=folder / '07_delivery', filetypes=[('JSON', '*.json')])
        if src:
            self.job('生成压缩包', lambda: core.bundle(folder, Path(src)), lambda s: self.show(self.local, s))

    def pick(self):
        folder = self.current()
        paths = filedialog.askopenfilenames(initialdir=folder)
        if paths:
            items = [Path(p).relative_to(folder).as_posix() for p in paths]
            self.attachments = list(dict.fromkeys(self.attachments + items))
            self.files.set(f'已选 {len(self.attachments)} 份 · ' + '、'.join(self.attachments)[:80])

    def confirm(self, title, content, label):
        dialog = tk.Toplevel(self.win)
        dialog.title(title)
        dialog.geometry('830x620')
        dialog.transient(self.win)
        box = ScrolledText(dialog, wrap='word')
        box.pack(fill='both', expand=True)
        box.insert('end', content)
        box.configure(state='disabled')
        accepted = []
        ttk.Button(dialog, text='取消', command=dialog.destroy).pack(side='left', padx=12, pady=10)
        ttk.Button(dialog, text=label, command=lambda: (accepted.append(True), dialog.destroy())).pack(
            side='right', padx=12, pady=10)
        dialog.grab_set()
        self.win.wait_window(dialog)
        return bool(accepted)

    def credentials(self):
        base, model, key = [f.get().strip() for f in self.fields]
        if not base or not model:
            raise ValueError('请填写接口根地址和模型 ID')
        if key and self.key_host != base:
            if not messagebox.askyesno('确认密钥接收方', f'将向 {base} 发送密钥，确认信任该服务？'):
                raise ValueError('已取消连接')
            self.key_host = base
        return base, model, key

    key_host = None

    def test(self):
        cfg = self.credentials()
        self.job('测试中', lambda: core.chat(*cfg, [{'role': 'user', 'content': 'Reply OK'}]),
                 lambda s: self.show(self.local, '已收到模型响应\n' + s[:300]))

    def clear_history(self):
        if self.folder:
            core.atomic_json(agent.history_path(self.folder), [])
        self.reset()

    def add_instruction(self):
        if self.session:
            msg = self.task.get('1.0', 'end').strip()
            if msg:
                self.session.pending.append(msg)
                self.task.delete('1.0', 'end')
                self.show(self.log, '已加入下一轮 · ' + msg)

    def stop_agent(self):
        if self.session:
            self.session.stop = True
            self.status.set('等待当前调用结束')

    def start_agent(self):
        folder = self.current()
        cfg = self.credentials()
        task = self.task.get('1.0', 'end').strip()
        if not task:
            raise ValueError('请先输入任务')
        session = agent.Session(folder, self.title, task, self.attachments, self.history)
        preview = ('本次最多 24 轮。模型可按需读取案例资料，文件内容和工具输出会发送至 '
                   + cfg[0] + ' / ' + cfg[1] + '。公开检索词会发送至 Crossref 或 GitHub。\n'
                   + ('本次允许自动写入研究文件、切换阶段和执行脚本。程序有当前用户权限，可访问其他文件和网络。'
                      if self.trusted.get() else '文件修改和本地执行前逐次确认。')
                   + '\n\n' + '\n\n'.join(m['content'] for m in session.payload()))
        if not self.confirm('连续任务 · 确认资料范围与执行权限', preview, '启动任务'):
            return
        agent.remember(folder, self.history, 'user', task)
        session.auto = self.trusted.get()
        self.trusted.set(False)
        self.session, self.agent_cfg = session, cfg
        self.task.delete('1.0', 'end')
        self.show(self.log, '任务 · ' + task)
        self.next_call()

    def end_agent(self, msg):
        session = self.session
        self.session = self.agent_cfg = None
        self.show(self.log, msg)
        if session:
            agent.remember(session.folder, self.history, 'assistant', msg)

    def next_call(self):
        s = self.session
        if s.stop:
            return self.end_agent('任务已停止。已完成的文件修改保留。')
        s.steer()
        if s.step >= agent.LIMIT:
            return self.end_agent('达到本次调用上限。可输入“继续上一任务”续接。')
        s.step += 1
        payload = s.payload()
        self.job(f'模型 {s.step}/{agent.LIMIT}', lambda: core.chat(*self.agent_cfg, payload),
                 self.receive_action)

    def receive_action(self, raw):
        s = self.session
        if s.stop or s.steer():
            return self.next_call()
        try:
            obj = agent.parse(raw)
        except ValueError:
            if raw.lstrip().startswith(('{', chr(96))) and not getattr(s, 'retry', False):
                s.retry = True
                s.feedback('未解析出完整 JSON。请缩小本次修改，只发一个合法 JSON。')
                return self.next_call()
            return self.end_agent('模型未按工具协议返回，已暂停。\n' + raw)
        action = obj['action']
        if action == 'finish':
            return self.end_agent(str(obj['answer']))
        s.note('assistant', raw)
        label = f"{s.step} · {action}  " + str(obj.get('path') or obj.get('query') or obj.get('name', ''))
        self.show(self.log, label)
        try:
            if action in ('write', 'replace'):
                diff, apply = agent.prepare(s.folder, obj)
                if diff and not s.auto and not self.confirm(label, diff, '确认修改'):
                    return self.end_agent('已取消修改，任务暂停。')
                if diff:
                    apply()
                return self.tool_done('文件已保存' if diff else '文件内容无变化')
            if action == 'next':
                index = list(self.sections).index(self.title) + 1
                if index >= len(self.sections) or not s.auto and not self.confirm('核对阶段依据', str(obj['evidence']), '进入下一阶段'):
                    return self.end_agent('已停留在当前阶段。')
                self.steps.selection_clear(0, 'end')
                self.steps.selection_set(index)
                self.stage()
                self.task.delete('1.0', 'end')
                s.update_stage(self.title)
                return self.tool_done('进入 ' + self.title)
            if action in ('run', 'check') and not s.auto:
                content = label + '\n本地执行具有当前用户权限。'
                if action == 'run':
                    content += '\n' + core.scoped(s.folder, obj['path']).read_text(encoding='utf-8-sig')
                if not self.confirm('本地执行', content, '运行'):
                    return self.end_agent('已取消执行，任务暂停。')
            if action in ('papers', 'github') and action in s.unavailable:
                return self.end_agent('检索服务不可用，重复请求已停止。可追加替代资料后续接。')
            def work():
                try:
                    return agent.execute(s.folder, obj)
                except Exception as exc:
                    return {'error': str(exc)}
            self.job('执行 ' + action, work, self.tool_done)
        except (KeyError, TypeError, ValueError, OSError) as exc:
            self.tool_done({'error': str(exc)})

    def tool_done(self, result):
        if isinstance(result, dict) and result.get('unavailable') in ('papers', 'github'):
            self.session.unavailable.add(result['unavailable'])
        self.session.feedback(result)
        self.show(self.log, str(result)[:600])
        self.next_call()


    def send(self):
        cfg = self.credentials()
        folder = self.current()
        task = self.task.get('1.0', 'end').strip()
        payload = core.messages(folder, self.title, task, self.attachments, self.history[-6:])
        preview = '\n\n'.join(m['role'] + '\n' + m['content'] for m in payload)
        if not self.confirm('发送到 ' + cfg[0] + ' · ' + cfg[1], preview, '发送本次请求'):
            return
        def received(answer):
            agent.remember(folder, self.history, 'user', task)
            agent.remember(folder, self.history, 'assistant', answer)
            self.show(self.log, '你  ·  ' + task + '\n\n' + answer)
            edit = core.proposal(answer)
            if edit:
                rel, content = edit
                path = core.scoped(folder, rel, True)
                original = path.read_bytes() if path.exists() else None
                old = (original or b'').decode('utf-8-sig')
                diff = ''.join(difflib.unified_diff(old.splitlines(True), content.splitlines(True), '原文件', rel))
                if diff and self.confirm('检查修改 · ' + rel, diff, '写入当前案例'):
                    core.apply_edit(folder, rel, original, content)
                    self.show(self.log, '已保存 ' + rel)
        self.job('模型响应中', lambda: core.chat(*cfg, payload), received)


if __name__ == '__main__':
    import sys
    use_tk = '--tk' in sys.argv
    if not use_tk:
        try:
            import desktop_server
            desktop_server.ROOT = ROOT
            if desktop_server.launch_web_desktop(ROOT):
                raise SystemExit(0)
        except SystemExit:
            raise
        except Exception:
            pass
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
