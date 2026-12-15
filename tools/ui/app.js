(() => {
  const tokenMeta = document.querySelector('meta[name="mw-token"]');
  const TOKEN = tokenMeta ? tokenMeta.content : '';
  if (window.location.search.includes('token=')) {
    window.history.replaceState({}, document.title, '/');
  }

  const $ = (id) => document.getElementById(id);
  const state = {
    data: null,
    seq: -1,
    activeTab: 'chat',
    seenToastIds: new Set(),
    activeApprovalId: null,
    lastLocalLen: 0,
    lastChatCount: 0,
    initializedStagePrompt: false,
    creds: {
      base_url: localStorage.getItem('mw_base_url') || '',
      model: localStorage.getItem('mw_model') || '',
      api_key: '',
    },
  };

  // ---------- 安全 API 封装 ----------
  async function api(path, body = null) {
    const opts = {
      method: body === null ? 'GET' : 'POST',
      headers: { 'X-MW-Token': TOKEN },
    };
    if (body !== null) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `请求失败 (${res.status})`);
    return data;
  }

  // ---------- XSS 安全转义与轻量 Markdown 渲染 ----------
  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function renderInline(text) {
    let s = esc(text);
    s = s.replace(/`([^`\n]+)`/g, '<code>$1</code>');
    s = s.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
    return s;
  }

  function renderMarkdown(raw) {
    const src = String(raw || '').replace(/\r\n/g, '\n');
    const blocks = [];
    const fenceRe = /```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g;
    let last = 0;
    let match;
    while ((match = fenceRe.exec(src)) !== null) {
      if (match.index > last) blocks.push({ type: 'text', value: src.slice(last, match.index) });
      blocks.push({ type: 'code', lang: match[1] || 'text', value: match[2] });
      last = fenceRe.lastIndex;
    }
    if (last < src.length) blocks.push({ type: 'text', value: src.slice(last) });

    return blocks.map((b) => {
      if (b.type === 'code') {
        const safeCode = esc(b.value.replace(/\n$/, ''));
        return `<div class="code-block"><div class="code-block-head"><span>${esc(b.lang)}</span><button class="btn-ghost-xs btn-copy-code" type="button">复制</button></div><pre><code>${safeCode}</code></pre></div>`;
      }
      const lines = b.value.split('\n');
      let out = '';
      let inUl = false;
      let inOl = false;
      const closeLists = () => {
        if (inUl) { out += '</ul>'; inUl = false; }
        if (inOl) { out += '</ol>'; inOl = false; }
      };
      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) { closeLists(); continue; }
        const hm = trimmed.match(/^(#{1,4})\s+(.+)$/);
        if (hm) {
          closeLists();
          const lvl = Math.min(4, hm[1].length);
          out += `<h${lvl}>${renderInline(hm[2])}</h${lvl}>`;
          continue;
        }
        if (trimmed.startsWith('> ')) {
          closeLists();
          out += `<blockquote>${renderInline(trimmed.slice(2))}</blockquote>`;
          continue;
        }
        const ulm = trimmed.match(/^[-*•]\s+(.+)$/);
        if (ulm) {
          if (inOl) { out += '</ol>'; inOl = false; }
          if (!inUl) { out += '<ul>'; inUl = true; }
          out += `<li>${renderInline(ulm[1])}</li>`;
          continue;
        }
        const olm = trimmed.match(/^\d+\.\s+(.+)$/);
        if (olm) {
          if (inUl) { out += '</ul>'; inUl = false; }
          if (!inOl) { out += '<ol>'; inOl = true; }
          out += `<li>${renderInline(olm[1])}</li>`;
          continue;
        }
        closeLists();
        out += `<p>${renderInline(trimmed)}</p>`;
      }
      closeLists();
      return out;
    }).join('');
  }

  function renderDiff(diffText) {
    return String(diffText || '').replace(/\r\n/g, '\n').split('\n').map((line) => {
      let cls = 'diff-line';
      if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@')) cls += ' hunk';
      else if (line.startsWith('+')) cls += ' add';
      else if (line.startsWith('-')) cls += ' del';
      return `<div class="${cls}">${esc(line || ' ')}</div>`;
    }).join('');
  }

  // ---------- Toast ----------
  function showToast(level, message) {
    const el = document.createElement('div');
    el.className = `toast ${level || 'info'}`;
    el.textContent = message;
    $('toastContainer').appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transform = 'translateX(12px)';
      el.style.transition = 'all 0.2s ease';
      setTimeout(() => el.remove(), 220);
    }, 3600);
  }

  // ---------- 主题切换 ----------
  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('mw_theme', theme);
    $('icSun').classList.toggle('hidden', theme === 'dark');
    $('icMoon').classList.toggle('hidden', theme !== 'dark');
  }
  applyTheme(localStorage.getItem('mw_theme') || 'light');

  $('btnTheme').addEventListener('click', () => {
    const cur = document.documentElement.getAttribute('data-theme');
    applyTheme(cur === 'dark' ? 'light' : 'dark');
  });

  // ---------- 标签页切换 ----------
  function switchTab(tab) {
    state.activeTab = tab;
    document.querySelectorAll('.seg-btn').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.tab === tab);
    });
    document.querySelectorAll('.tab-panel').forEach((panel) => {
      panel.classList.toggle('active', panel.id === `tab-${tab}`);
    });
    if (tab === 'local') $('badgeLocal').classList.add('hidden');
  }
  document.querySelectorAll('.seg-btn').forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });

  // ---------- 模型配置抽屉 ----------
  function updateModelBadge() {
    const ready = Boolean(state.creds.base_url && state.creds.model);
    $('modelDot').classList.toggle('ready', ready);
    $('modelLabel').textContent = ready ? state.creds.model : '模型设置';
  }

  function openSettings() {
    $('cfgBaseUrl').value = state.creds.base_url;
    $('cfgModel').value = state.creds.model;
    $('cfgApiKey').value = state.creds.api_key;
    $('settingsBackdrop').classList.remove('hidden');
    $('settingsDrawer').classList.remove('hidden');
    $('cfgBaseUrl').focus();
  }
  function closeSettings() {
    state.creds.base_url = $('cfgBaseUrl').value.trim();
    state.creds.model = $('cfgModel').value.trim();
    state.creds.api_key = $('cfgApiKey').value.trim();
    localStorage.setItem('mw_base_url', state.creds.base_url);
    localStorage.setItem('mw_model', state.creds.model);
    updateModelBadge();
    $('settingsBackdrop').classList.add('hidden');
    $('settingsDrawer').classList.add('hidden');
  }

  $('btnSettings').addEventListener('click', openSettings);
  $('btnCloseSettings').addEventListener('click', closeSettings);
  $('btnSaveSettings').addEventListener('click', closeSettings);
  $('settingsBackdrop').addEventListener('click', closeSettings);
  $('btnToggleKey').addEventListener('click', () => {
    const inp = $('cfgApiKey');
    const isPwd = inp.type === 'password';
    inp.type = isPwd ? 'text' : 'password';
    $('btnToggleKey').textContent = isPwd ? '隐藏' : '显示';
  });
  $('btnTestConn').addEventListener('click', async () => {
    state.creds.base_url = $('cfgBaseUrl').value.trim();
    state.creds.model = $('cfgModel').value.trim();
    state.creds.api_key = $('cfgApiKey').value.trim();
    localStorage.setItem('mw_base_url', state.creds.base_url);
    localStorage.setItem('mw_model', state.creds.model);
    updateModelBadge();
    try {
      await api('/api/model/test', state.creds);
      closeSettings();
      switchTab('local');
      pollNow();
    } catch (err) {
      showToast('error', err.message);
    }
  });

  // ---------- 导入模态框 ----------
  function openImport() {
    $('importSource').value = '';
    $('importName').value = '';
    $('importBackdrop').classList.remove('hidden');
    $('importModal').classList.remove('hidden');
  }
  function closeImport() {
    $('importBackdrop').classList.add('hidden');
    $('importModal').classList.add('hidden');
  }
  $('btnImportOpen').addEventListener('click', openImport);
  $('btnCloseImport').addEventListener('click', closeImport);
  $('btnCancelImport').addEventListener('click', closeImport);
  $('importBackdrop').addEventListener('click', closeImport);

  $('btnPickImportFolder').addEventListener('click', async () => {
    try {
      const res = await api('/api/dialog/pick', { kind: 'import_folder' });
      if (res.path) {
        $('importSource').value = res.path;
        if (!$('importName').value.trim() && res.suggested_name) $('importName').value = res.suggested_name;
      }
    } catch (err) { showToast('error', err.message); }
  });
  $('btnPickImportZip').addEventListener('click', async () => {
    try {
      const res = await api('/api/dialog/pick', { kind: 'import_zip' });
      if (res.path) {
        $('importSource').value = res.path;
        if (!$('importName').value.trim() && res.suggested_name) $('importName').value = res.suggested_name;
      }
    } catch (err) { showToast('error', err.message); }
  });
  $('btnConfirmImport').addEventListener('click', async () => {
    try {
      await api('/api/case/import', {
        source: $('importSource').value.trim(),
        name: $('importName').value.trim(),
      });
      closeImport();
      pollNow();
    } catch (err) { showToast('error', err.message); }
  });

  // ---------- 检索模态框 ----------
  function openLookup() {
    $('lookupQuery').value = '';
    $('lookupBackdrop').classList.remove('hidden');
    $('lookupModal').classList.remove('hidden');
    $('lookupQuery').focus();
  }
  function closeLookup() {
    $('lookupBackdrop').classList.add('hidden');
    $('lookupModal').classList.add('hidden');
  }
  $('btnLookup').addEventListener('click', openLookup);
  $('btnCloseLookup').addEventListener('click', closeLookup);
  $('btnCancelLookup').addEventListener('click', closeLookup);
  $('lookupBackdrop').addEventListener('click', closeLookup);
  $('btnConfirmLookup').addEventListener('click', async () => {
    try {
      await api('/api/lookup', { query: $('lookupQuery').value });
      closeLookup();
    } catch (err) { showToast('error', err.message); }
  });
  $('lookupQuery').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') $('btnConfirmLookup').click();
  });

  // ---------- 审批模态框 ----------
  async function resolveApproval(approved) {
    if (!state.activeApprovalId) return;
    const id = state.activeApprovalId;
    state.activeApprovalId = null;
    $('approvalBackdrop').classList.add('hidden');
    $('approvalModal').classList.add('hidden');
    try {
      await api('/api/approval/resolve', { id, approved });
      pollNow();
    } catch (err) { showToast('error', err.message); }
  }
  $('btnApprovalCancel').addEventListener('click', () => resolveApproval(false));
  $('btnApprovalConfirm').addEventListener('click', () => resolveApproval(true));

  // ---------- 顶部与工具箱动作 ----------
  $('caseSelect').addEventListener('change', async (e) => {
    try {
      const snap = await api('/api/case/select', { name: e.target.value });
      renderState(snap);
    } catch (err) { showToast('error', err.message); }
  });

  $('btnOpenDir').addEventListener('click', async () => {
    try { await api('/api/case/open', {}); } catch (err) { showToast('error', err.message); }
  });

  $('btnRunCheck').addEventListener('click', async () => {
    try {
      await api('/api/tools/check', { action: $('checkSelect').value });
      switchTab('local');
      pollNow();
    } catch (err) { showToast('error', err.message); }
  });

  $('btnRunScript').addEventListener('click', async () => {
    try {
      const picked = await api('/api/dialog/pick', { kind: 'script' });
      if (picked.path) {
        await api('/api/tools/script', { path: picked.path });
        switchTab('local');
        pollNow();
      }
    } catch (err) { showToast('error', err.message); }
  });

  $('btnBundle').addEventListener('click', async () => {
    try {
      const picked = await api('/api/dialog/pick', { kind: 'bundle' });
      if (picked.path) {
        await api('/api/tools/bundle', { path: picked.path });
        switchTab('local');
        pollNow();
      }
    } catch (err) { showToast('error', err.message); }
  });

  $('btnCopyLocal').addEventListener('click', () => {
    navigator.clipboard?.writeText($('localOutput').textContent || '');
    showToast('info', '已复制本地输出');
  });
  $('btnClearLocal').addEventListener('click', () => {
    $('localOutput').textContent = '已清空视图。';
  });

  // ---------- 输入盒动作 ----------
  $('btnPickFiles').addEventListener('click', async () => {
    try {
      const snap = await api('/api/dialog/pick', { kind: 'attachments' });
      renderState(snap);
    } catch (err) { showToast('error', err.message); }
  });

  $('btnClearHistory').addEventListener('click', async () => {
    try {
      const snap = await api('/api/history/clear', {});
      renderState(snap);
    } catch (err) { showToast('error', err.message); }
  });

  async function triggerSendOnce() {
    const task = $('taskInput').value.trim();
    if (!task) return showToast('error', '请先输入任务指令');
    try {
      await api('/api/chat/send', { ...state.creds, task });
      switchTab('chat');
      pollNow();
    } catch (err) { showToast('error', err.message); }
  }

  async function triggerStartAgent() {
    const task = $('taskInput').value.trim();
    if (!task) return showToast('error', '请先输入任务指令');
    const auto = $('autoToggle').checked;
    try {
      await api('/api/agent/start', { ...state.creds, task, auto });
      $('autoToggle').checked = false;
      $('taskInput').value = '';
      switchTab('chat');
      pollNow();
    } catch (err) { showToast('error', err.message); }
  }

  $('btnSendOnce').addEventListener('click', triggerSendOnce);
  $('btnStartAgent').addEventListener('click', triggerStartAgent);

  $('btnSteer').addEventListener('click', async () => {
    const msg = $('taskInput').value.trim();
    if (!msg) return;
    try {
      await api('/api/agent/steer', { message: msg });
      $('taskInput').value = '';
      pollNow();
    } catch (err) { showToast('error', err.message); }
  });

  $('btnStop').addEventListener('click', async () => {
    try {
      await api('/api/agent/stop', {});
      pollNow();
    } catch (err) { showToast('error', err.message); }
  });

  $('taskInput').addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      if (state.data?.agent_running) $('btnSteer').click();
      else triggerStartAgent();
    }
  });

  // 快捷起手卡
  document.querySelectorAll('.starter-card').forEach((card) => {
    card.addEventListener('click', () => {
      $('taskInput').value = card.dataset.prompt || '';
      $('taskInput').focus();
    });
  });

  // 复制代码块事件代理
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.btn-copy-code');
    if (!btn) return;
    const code = btn.closest('.code-block')?.querySelector('pre code')?.textContent || '';
    navigator.clipboard?.writeText(code);
    btn.textContent = '已复制';
    setTimeout(() => { btn.textContent = '复制'; }, 1400);
  });

  // ESC 关闭非阻塞模态
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (!$('settingsDrawer').classList.contains('hidden')) closeSettings();
      if (!$('importModal').classList.contains('hidden')) closeImport();
      if (!$('lookupModal').classList.contains('hidden')) closeLookup();
    }
  });

  // ---------- 渲染状态 ----------
  function renderState(snap) {
    state.data = snap;
    state.seq = snap.seq;

    // 环境变量默认填充（仅首次未配置时）
    if (!state.creds.base_url && snap.env_defaults?.base_url) {
      state.creds.base_url = snap.env_defaults.base_url;
    }
    if (!state.creds.model && snap.env_defaults?.model) {
      state.creds.model = snap.env_defaults.model;
    }
    $('envKeyHint').classList.toggle('hidden', !snap.env_defaults?.has_env_key);
    updateModelBadge();

    // 案例下拉
    const caseSel = $('caseSelect');
    const opts = ['<option value="">未选择案例</option>']
      .concat(snap.cases.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`))
      .join('');
    if (caseSel.innerHTML !== opts) caseSel.innerHTML = opts;
    caseSel.value = snap.active_case || '';
    caseSel.disabled = snap.busy || snap.agent_running;

    // 状态胶囊
    $('statusText').textContent = snap.status || '本地就绪';
    $('statusPill').classList.toggle('busy', Boolean(snap.busy || snap.agent_running));

    // 研究阶段侧边栏
    $('stageProgress').textContent = `${snap.step_index + 1} / ${snap.stages.length}`;
    $('activeStageChip').textContent = snap.stage_title;
    const stageList = $('stageList');
    stageList.innerHTML = snap.stages.map((st) => {
      const cls = st.index === snap.step_index ? 'stage-item active'
        : (st.index < snap.step_index ? 'stage-item done' : 'stage-item');
      const num = String(st.index).padStart(2, '0');
      const shortTitle = st.title.replace(/^\d+\.\s*/, '');
      return `<button class="${cls}" data-idx="${st.index}" ${snap.busy || snap.agent_running ? 'disabled' : ''}>
        <span class="stage-num">${st.index < snap.step_index ? '✓' : num}</span>
        <span class="stage-name">${esc(shortTitle)}</span>
      </button>`;
    }).join('');
    stageList.querySelectorAll('.stage-item').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          const nextSnap = await api('/api/stage/select', { index: Number(btn.dataset.idx) });
          $('taskInput').value = `推进「${nextSnap.stage_title}」。依据所选资料，给出可核验的阶段产物和仍需执行的步骤。`;
          renderState(nextSnap);
        } catch (err) { showToast('error', err.message); }
      });
    });

    // 本地检查下拉
    const checkSel = $('checkSelect');
    if (checkSel.options.length !== snap.checks.length) {
      checkSel.innerHTML = snap.checks.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
    }
    $('btnRunCheck').disabled = snap.busy;

    // 阶段要求面板
    const activeStage = snap.stages[snap.step_index];
    if (activeStage) {
      $('guideTitle').textContent = activeStage.title;
      $('guideBody').innerHTML = renderMarkdown(activeStage.body);
      if (!state.initializedStagePrompt && !$('taskInput').value.trim()) {
        $('taskInput').value = `推进「${activeStage.title}」。依据所选资料，给出可核验的阶段产物和仍需执行的步骤。`;
        state.initializedStagePrompt = true;
      }
    }

    // 附件条
    const attBar = $('attachmentBar');
    if (snap.attachments.length) {
      attBar.classList.remove('hidden');
      attBar.innerHTML = snap.attachments.map((rel) =>
        `<span class="att-chip" title="${esc(rel)}"><span>${esc(rel)}</span><button data-rel="${esc(rel)}" type="button" aria-label="移除">×</button></span>`
      ).join('');
      attBar.querySelectorAll('button').forEach((b) => {
        b.addEventListener('click', async () => {
          const nextSnap = await api('/api/attachments/remove', { path: b.dataset.rel });
          renderState(nextSnap);
        });
      });
    } else {
      attBar.classList.add('hidden');
      attBar.innerHTML = '';
    }

    // 对话流
    const stream = $('chatStream');
    const empty = $('chatEmpty');
    $('emptyTitle').textContent = snap.active_case
      ? `${snap.active_case} · ${snap.stage_title}`
      : '导入赛题，开启研写一体化工作流';

    if (snap.chat.length === 0) {
      empty.classList.remove('hidden');
      stream.classList.add('hidden');
      $('badgeChat').classList.add('hidden');
    } else {
      empty.classList.add('hidden');
      stream.classList.remove('hidden');
      $('badgeChat').classList.remove('hidden');
      $('badgeChat').textContent = String(snap.chat.length);

      if (snap.chat.length !== state.lastChatCount) {
        stream.innerHTML = snap.chat.map((item) => {
          if (item.kind === 'tool') {
            return `<details class="tool-card ${item.is_error ? 'error' : ''}">
              <summary>
                <span class="tool-step">#${esc(item.step || '')}</span>
                <span class="tool-action">${esc(item.action || 'tool')}</span>
                <span class="tool-target">${esc(item.target || '')}</span>
                <span>${esc(item.ts || '')}</span>
              </summary>
              <pre class="tool-body">${esc(item.content)}</pre>
            </details>`;
          }
          if (item.kind === 'system') {
            return `<div class="msg-card system">${esc(item.content)}</div>`;
          }
          const isUser = item.kind === 'user';
          const tag = item.badge ? `<span class="role-tag">${esc(item.badge)}</span>` : '';
          return `<div class="msg-card ${isUser ? 'user' : 'assistant'}">
            <div class="msg-meta">
              <span class="msg-role">${isUser ? '你' : '建模助手'} ${tag}</span>
              <span>${esc(item.ts || '')}</span>
            </div>
            <div class="markdown-body">${renderMarkdown(item.content)}</div>
          </div>`;
        }).join('');
        state.lastChatCount = snap.chat.length;
        const vp = document.querySelector('.viewport');
        if (state.activeTab === 'chat') vp.scrollTop = vp.scrollHeight;
      }
    }

    // 本地输出
    if (snap.local_output && snap.local_output.length !== state.lastLocalLen) {
      $('localOutput').textContent = snap.local_output;
      state.lastLocalLen = snap.local_output.length;
      if (state.activeTab !== 'local') $('badgeLocal').classList.remove('hidden');
    }

    // 底部操作按钮切换
    $('idleActions').classList.toggle('hidden', Boolean(snap.agent_running));
    $('runningActions').classList.toggle('hidden', !snap.agent_running);
    $('btnSendOnce').disabled = snap.busy;
    $('btnStartAgent').disabled = snap.busy;

    // 审批弹窗
    if (snap.approval && snap.approval.id !== state.activeApprovalId) {
      state.activeApprovalId = snap.approval.id;
      $('approvalTitle').textContent = snap.approval.title;
      $('approvalSubtitle').textContent = snap.approval.subtitle || '';
      $('btnApprovalConfirm').textContent = snap.approval.confirm_label || '确认';
      if (snap.approval.is_diff) {
        $('approvalDiffView').innerHTML = renderDiff(snap.approval.content);
        $('approvalDiffView').classList.remove('hidden');
        $('approvalTextView').classList.add('hidden');
      } else {
        $('approvalTextView').textContent = snap.approval.content;
        $('approvalTextView').classList.remove('hidden');
        $('approvalDiffView').classList.add('hidden');
      }
      $('approvalBackdrop').classList.remove('hidden');
      $('approvalModal').classList.remove('hidden');
    } else if (!snap.approval && state.activeApprovalId) {
      state.activeApprovalId = null;
      $('approvalBackdrop').classList.add('hidden');
      $('approvalModal').classList.add('hidden');
    }

    // Toast 同步
    for (const t of snap.toasts || []) {
      if (!state.seenToastIds.has(t.id)) {
        state.seenToastIds.add(t.id);
        showToast(t.level, t.message);
      }
    }
  }

  // ---------- 轮询与关闭 ----------
  let pollTimer = null;
  async function pollNow() {
    if (pollTimer) clearTimeout(pollTimer);
    try {
      const snap = await api('/api/state');
      if (snap.seq !== state.seq || !state.data) renderState(snap);
      const delay = (snap.busy || snap.agent_running || snap.approval) ? 350 : 1800;
      pollTimer = setTimeout(pollNow, delay);
    } catch {
      pollTimer = setTimeout(pollNow, 2500);
    }
  }

  window.addEventListener('beforeunload', () => {
    try {
      fetch('/api/shutdown', {
        method: 'POST',
        headers: { 'X-MW-Token': TOKEN, 'Content-Type': 'application/json' },
        body: '{}',
        keepalive: true,
      });
    } catch { /* ignore */ }
  });

  pollNow();
})();
