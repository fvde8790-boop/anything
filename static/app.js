/* 아무거나 (Anything) 웹 — 아무거나 v2 와 같은 화면·흐름 (바닐라 JS) */
(function () {
  'use strict';

  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));

  const state = {
    config: null, user: null, settings: null, view: 'chat', authMode: 'login',
    convs: [], conv: null, messages: [], sending: false, thinkOpen: {}, seen: {},
    knowledge: [], memory: [], taught: { approved: [], mine: [], counts: {} },
    admin: { status: 'pending', items: [], counts: {}, stats: null },
    models: null, desktopStatus: null,
  };

  const SRC_LABEL = {
    taught: '가르친 답', starter: '기본 자료', memory: '장기 기억', memory_save: '장기 기억에 저장',
    context: '대화 맥락', math: '직접 계산', clock: '컴퓨터 시계', wiki_online: '위키백과에서 새로 배움',
    wiki_saved: '저장된 지식', neural: '직접 학습한 신경망', corpus: '대화 문맥', fallback: '솔직하게 모름',
    care: '마음 안전', calm: '차분한 표준어', command: '명령', pending: '승인 대기 중',
  };
  const KIND_LABEL = { teach: '가르치기', fix: '고쳐주기', like: '좋아요', seed: '기본 공용' };
  const STATUS_LABEL = { pending: ['승인 대기 중', 'badge-amber'], approved: ['승인됨', 'badge-green'], rejected: ['반려됨', 'badge-red'] };

  const ICON = {
    copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="8" y="8" width="13" height="13" rx="2.5"/><path d="M16 8V6.5A2.5 2.5 0 0 0 13.5 4h-7A2.5 2.5 0 0 0 4 6.5v7A2.5 2.5 0 0 0 6.5 16H8"/></svg>',
    like: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 10v11"/><path d="M15 5.9 14 10h5.8a2 2 0 0 1 1.9 2.6l-2.3 8a2 2 0 0 1-1.9 1.4H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.8a2 2 0 0 0 1.8-1.1L12 2a3.1 3.1 0 0 1 3 3.9Z"/></svg>',
    fix: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/></svg>',
    think: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="4.5" cy="6" r="1" fill="currentColor" stroke="none"/><circle cx="4.5" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="4.5" cy="18" r="1" fill="currentColor" stroke="none"/><path d="M9 6h11M9 12h11M9 18h11"/></svg>',
    send: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5"/><path d="m5 12 7-7 7 7"/></svg>',
  };

  const GOOGLE_SVG = '<svg viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34.1 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34.1 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C41.4 35.6 44 30.3 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>';
  const DISCORD_SVG = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20.3 4.4A19.8 19.8 0 0 0 15.4 3c-.2.4-.5.9-.6 1.3a18.3 18.3 0 0 0-5.6 0C9 3.9 8.7 3.4 8.5 3a19.7 19.7 0 0 0-4.9 1.5C.5 9.1-.3 13.7.1 18.2a20 20 0 0 0 6 3c.5-.7.9-1.4 1.3-2.2-.7-.3-1.4-.6-2-1l.5-.4a14.2 14.2 0 0 0 12.2 0l.5.4c-.6.4-1.3.7-2 1 .4.8.8 1.5 1.3 2.2a20 20 0 0 0 6-3c.5-5.3-.8-9.9-3.6-13.8zM8 15.4c-1.2 0-2.1-1.1-2.1-2.4S6.8 10.6 8 10.6s2.2 1.1 2.1 2.4c0 1.3-1 2.4-2.1 2.4zm8 0c-1.2 0-2.1-1.1-2.1-2.4s.9-2.4 2.1-2.4 2.2 1.1 2.1 2.4c0 1.3-.9 2.4-2.1 2.4z"/></svg>';

  // --------------------------------------------------------------- 유틸
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function linkify(escaped) {
    return escaped.replace(/(https?:\/\/[^\s<]+)/g, (u) => `<a href="${u}" target="_blank" rel="noopener">${u}</a>`);
  }
  function parseTs(s) {
    if (!s) return null;
    const t = String(s);
    const d = new Date(/[zZ]$|[+-]\d\d:?\d\d$/.test(t) ? t : t.replace(' ', 'T') + 'Z');
    return isNaN(d.getTime()) ? null : d;
  }
  function relTime(s) {
    const d = parseTs(s);
    if (!d) return '';
    const diff = (Date.now() - d.getTime()) / 1000;
    if (diff < 60) return '방금';
    if (diff < 3600) return Math.floor(diff / 60) + '분 전';
    if (diff < 86400) return Math.floor(diff / 3600) + '시간 전';
    if (diff < 172800) return '어제';
    return (d.getMonth() + 1) + '월 ' + d.getDate() + '일';
  }
  function fmtDate(s) {
    const d = parseTs(s);
    return d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` : '';
  }
  function toast(msg, isErr, ms) {
    const box = $('#toasts');
    const el = document.createElement('div');
    el.className = 'toast' + (isErr ? ' err' : '');
    el.textContent = msg;
    box.appendChild(el);
    setTimeout(() => {
      el.classList.add('out');
      setTimeout(() => el.remove(), 240);
    }, ms || 3200);
  }

  async function api(path, opts) {
    opts = opts || {};
    const init = { method: opts.method || 'GET', headers: {}, credentials: 'same-origin' };
    if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
    try {
      const r = await fetch(path, init);
      let data = {};
      try { data = await r.json(); } catch (e) { data = {}; }
      data._status = r.status;
      return data;
    } catch (e) {
      return { ok: false, _status: 0, error: 'network', message: '서버에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.' };
    }
  }

  const AUTH_ERRORS = {
    google_not_configured: 'Google 로그인 키가 아직 설정되지 않았어요. 로컬 계정으로 로그인할 수 있어요.',
    discord_not_configured: 'Discord 로그인 키가 아직 설정되지 않았어요. 로컬 계정으로 로그인할 수 있어요.',
    google_state_mismatch: 'Google 로그인 확인 값이 맞지 않아요. 다시 시도해 주세요.',
    discord_state_mismatch: 'Discord 로그인 확인 값이 맞지 않아요. 다시 시도해 주세요.',
    google_denied: 'Google 로그인이 취소되었어요.',
    discord_denied: 'Discord 로그인이 취소되었어요.',
    google_failed: 'Google 로그인에 실패했어요. 잠시 뒤 다시 시도해 주세요.',
    discord_failed: 'Discord 로그인에 실패했어요. 잠시 뒤 다시 시도해 주세요.',
    google_error: 'Google 로그인 중 문제가 생겼어요.',
    discord_error: 'Discord 로그인 중 문제가 생겼어요.',
  };

  function handleAuthParams() {
    const u = new URL(location.href);
    const p = u.searchParams;
    let changed = false;
    const ok = p.get('auth');
    if (ok) {
      const nm = ok === 'google_ok' ? 'Google' : ok === 'discord_ok' ? 'Discord' : ok;
      toast(nm + ' 계정으로 로그인했어요!');
      p.delete('auth'); changed = true;
    }
    const err = p.get('auth_error');
    if (err) {
      toast(AUTH_ERRORS[err] || ('로그인 중 문제가 생겼어요 (' + err + ')'), true, 5200);
      p.delete('auth_error'); changed = true;
    }
    if (changed) {
      const q = p.toString();
      history.replaceState(null, '', u.pathname + (q ? '?' + q : '') + u.hash);
    }
  }

  // --------------------------------------------------------------- 로그인 화면
  function setupLogin() {
    const c = state.config || {};
    if (c.desktop) {
      // 로컬 데스크톱(v3): OAuth 대신 이 PC 안의 로컬 계정만 (인터넷 없이도 동작)
      const sep = $('.oauth-sep'), oa = $('#oauth-login');
      if (sep) sep.classList.add('hidden');
      if (oa) oa.classList.add('hidden');
      const note = $('.login-note');
      if (note) note.innerHTML = '이 PC 안에서만 저장되고 동작해요. 비밀번호는 해시로만 보관하고, 인터넷이 없어도 그대로 쓸 수 있어요.';
    }
    const g = $('#btn-google'), d = $('#btn-discord');
    if (g) {
      $('#google-soon').classList.toggle('hidden', !!c.googleLoginEnabled);
      const gh = $('#google-hint');
      if (!c.googleLoginEnabled) { gh.textContent = c.googleHint || 'Google 로그인 키 설정 대기 중'; gh.classList.remove('hidden'); }
      else gh.classList.add('hidden');
    }
    if (d) {
      $('#discord-soon').classList.toggle('hidden', !!c.discordLoginEnabled);
      const dh = $('#discord-hint');
      if (!c.discordLoginEnabled) { dh.textContent = c.discordHint || 'Discord 로그인 키 설정 대기 중'; dh.classList.remove('hidden'); }
      else dh.classList.add('hidden');
    }
  }

  function setAuthMode(mode) {
    state.authMode = mode;
    const signup = mode === 'signup';
    $('#login-title').textContent = signup ? '처음 뵙겠어요!' : '다시 만나서 반가워요';
    $('#login-sub').textContent = signup ? '이름과 비밀번호만 정하면 바로 시작할 수 있어요.' : ((state.config && state.config.desktop) ? '이 PC에 저장된 내 계정으로 이어서 시작해요.' : '이 서버에 저장된 내 계정으로 이어서 시작해요.');
    $('#pw2-wrap').classList.toggle('hidden', !signup);
    $('#btn-auth').textContent = signup ? '계정 만들기' : '로그인';
    $('#btn-mode').textContent = signup ? '← 로그인으로 돌아가기' : '＋ 새 계정 만들기';
    $('#in-pw').setAttribute('autocomplete', signup ? 'new-password' : 'current-password');
    const err = $('#login-err');
    if (err) err.remove();
  }

  function showLogin() {
    $('#app').classList.add('hidden');
    $('#login').classList.remove('hidden');
    setupLogin();
    setAuthMode(state.authMode || 'login');
  }

  async function submitAuth() {
    const name = $('#in-name').value.trim();
    const pw = $('#in-pw').value;
    const pw2 = $('#in-pw2').value;
    const old = $('#login-err'); if (old) old.remove();
    const fail = (m) => {
      const p = document.createElement('p');
      p.id = 'login-err'; p.style.cssText = 'color:var(--red);font-size:12.5px;font-weight:700;margin:10px 0 0';
      p.textContent = m; $('#btn-auth').insertAdjacentElement('afterend', p);
      toast(m, true);
    };
    if (!name) return fail('이름을 적어 주세요.');
    if (pw.length < 4) return fail('비밀번호는 4자 이상으로 정해 주세요.');
    const path = state.authMode === 'signup' ? '/api/auth/signup' : '/api/auth/login';
    const body = state.authMode === 'signup' ? { name, password: pw, password2: pw2 } : { name, password: pw };
    const btn = $('#btn-auth'); btn.disabled = true;
    const res = await api(path, { method: 'POST', body });
    btn.disabled = false;
    if (!res.ok) return fail(res.message || '로그인하지 못했어요.');
    state.user = res.user;
    $('#in-pw').value = ''; $('#in-pw2').value = '';
    toast(res.user.name + '님, 반가워요!');
    try { history.replaceState(null, '', location.pathname); } catch (e) { /* ignore */ }
    await enterApp();
  }

  async function startOAuth(provider) {
    const c = state.config || {};
    if (c[provider + 'LoginEnabled']) { location.href = '/api/auth/' + provider; return; }
    toast(c[provider + 'Hint'] || (provider + ' 로그인 키 설정 대기 중'), false, 4500);
  }

  // --------------------------------------------------------------- 앱 진입
  function applySettings() {
    const s = state.settings || {};
    document.documentElement.dataset.theme = s.theme === 'dark' ? 'dark' : 'light';
    document.documentElement.style.setProperty('--fs-chat', (Number(s.font_size || 12) * 1.2).toFixed(1) + 'px');
  }

  async function enterApp() {
    $('#login').classList.add('hidden');
    $('#app').classList.remove('hidden');
    const sr = await api('/api/settings');
    state.settings = sr.settings || (state.config && state.config.defaultSettings) || { young_kk: true, theme: 'light', font_size: 12, temperature: 0.4, auto_wiki: true, show_thinking: true };
    applySettings();
    renderAccountChip();
    await refreshConvs();
    const h = (location.hash || '').replace('#', '');
    const allowed = ['chat', 'knowledge', 'memory', 'teach', 'settings', 'admin'];
    const target = allowed.includes(h) ? h : 'chat';
    if (target === 'chat') await restoreLastConv();
    await setView(target);
  }

  async function restoreLastConv() {
    let id = null;
    try { id = localStorage.getItem('anything_last_conv'); } catch (e) { id = null; }
    if (!id) return;
    if (!state.convs.some((c) => c.id === id)) { try { localStorage.removeItem('anything_last_conv'); } catch (e) { /* ignore */ } return; }
    const r = await api('/api/conversations/' + encodeURIComponent(id));
    if (r.ok) { state.conv = r.conversation; state.messages = r.conversation.messages || []; state.messages.forEach((m) => { state.seen[m.id] = 1; }); }
  }

  function rememberConv(id) {
    try { if (id) localStorage.setItem('anything_last_conv', id); else localStorage.removeItem('anything_last_conv'); } catch (e) { /* ignore */ }
  }

  async function refreshConvs() {
    const r = await api('/api/conversations');
    if (r.ok) state.convs = r.conversations || [];
    renderConvList();
  }

  function renderConvList() {
    const list = $('#conv-list');
    if (!state.convs.length) {
      list.innerHTML = '<div class="muted" style="font-size:12px;padding:8px 8px 4px">아직 대화가 없어요.<br>첫 말을 걸어 보세요!</div>';
      return;
    }
    list.innerHTML = state.convs.map((c) => (
      `<div class="conv-item${state.view === 'chat' && state.conv && state.conv.id === c.id ? ' active' : ''}" data-cid="${esc(c.id)}">
        <div class="ct">${esc(c.title)}</div><div class="cd">${esc(relTime(c.updated))}</div>
        <button class="del" data-del="${esc(c.id)}" title="대화 지우기">×</button>
      </div>`)).join('');
  }

  function renderAccountChip() {
    const u = state.user;
    const chip = $('#account-chip');
    if (!u) { chip.innerHTML = ''; return; }
    const sub = (state.config && state.config.desktop ? '로컬 데스크톱' : (u.provider === 'google' ? 'Google 계정' : u.provider === 'discord' ? 'Discord 계정' : '로컬 계정')) + ' · 무제한';
    chip.innerHTML = `<div class="avatar">${u.picture ? `<img src="${esc(u.picture)}" alt="">` : esc((u.name || '?').slice(0, 1))}</div>
      <div class="who"><div class="nm">${esc(u.name)}</div><div class="sub">${esc(sub)}</div></div>
      <button class="logout" id="btn-logout">로그아웃</button>`;
  }

  function navItems() {
    const items = [
      ['knowledge', '▤', '지식 창고'], ['memory', '◈', '기억 창고'], ['teach', '✎', '가르치기'], ['settings', '⚙', '설정'],
    ];
    if (state.user && (state.user.isAdmin || (state.config && state.config.adminConfigured))) {
      items.push(['admin', state.user.isAdmin ? '🛡' : '🔒', '관리자 승인']);
    }
    return items;
  }

  function renderNav() {
    const pending = (state.admin && state.admin.counts && state.admin.counts.pending) || 0;
    $('#nav').innerHTML = navItems().map(([id, ico, label]) => (
      `<button class="nav-item${state.view === id ? ' active' : ''}" data-view="${id}"><span class="ico">${ico}</span>${label}${id === 'admin' && state.user && state.user.isAdmin && pending ? `<span class="dot">${pending}</span>` : ''}</button>`
    )).join('');
  }

  // 상단 ⋯ 빠른 메뉴 (지식·기억·가르치기·설정·관리자 + 테마 전환)
  function toggleQuickMenu(force) {
    const menu = $('#quick-menu');
    if (!menu) return;
    const show = (force !== undefined) ? !!force : menu.classList.contains('hidden');
    const btn = $('#btn-quick');
    if (!show) {
      menu.classList.add('hidden');
      if (btn) btn.setAttribute('aria-expanded', 'false');
      return;
    }
    const dark = state.settings && state.settings.theme === 'dark';
    menu.innerHTML = navItems().map(([id, ico, label]) => (
      `<button class="quick-item" role="menuitem" data-quick-view="${id}"><span class="ico">${ico}</span>${label}</button>`
    )).join('') + `<div class="quick-sep"></div>
      <button class="quick-item" role="menuitem" data-quick-theme="1"><span class="ico">${dark ? '☀' : '☾'}</span>${dark ? '라이트 모드로' : '다크 모드로'}</button>`;
    menu.classList.remove('hidden');
    if (btn) btn.setAttribute('aria-expanded', 'true');
  }

  const VIEW_META = {
    chat: ['아무거나', '질문 분석 → 기억·문맥 검색 → 추론·정리 → 답변 생성'],
    knowledge: ['지식 창고', '위키백과에서 배워 공용 저장소에 저장해요. 모든 계정에서 함께 쓰고, 인터넷 없이도 답해요.'],
    memory: ['기억 창고', '이름·취향처럼 오래 기억할 사실이에요. 이 계정에만 저장되고 다른 계정과 섞이지 않아요.'],
    teach: ['가르치기', '질문과 답을 알려주면 승인 대기열에 올라가요. 관리자가 승인하면 모든 계정(웹·Windows)에서 함께 배워요.'],
    settings: ['설정', '자동 위키 검색, 영크크 모드, 테마, 글자 크기, 창의성을 바꿀 수 있어요.'],
    admin: ['관리자 승인 패널', '사용자들이 /가르치기·/고쳐·/좋아요로 올린 내용을 승인·반려·삭제해요. 승인된 것만 모든 사용자에게 공유돼요.'],
  };

  async function setView(view) {
    state.view = view;
    closeSidebar();
    const appEl = $('#app'); if (appEl) appEl.dataset.view = view;
    toggleQuickMenu(false);
    try { history.replaceState(null, '', view === 'chat' ? location.pathname : '#' + view); } catch (e) { /* ignore */ }
    const meta = VIEW_META[view] || VIEW_META.chat;
    $('#view-title').textContent = meta[0];
    $('#view-sub').textContent = meta[1];
    renderNav();
    renderConvList();
    const v = $('#view');
    v.className = 'view' + (view === 'chat' ? ' no-pad' : '');
    if (view === 'chat') { renderChatView(); return; }
    v.innerHTML = '<div class="muted" style="padding:30px 4px">불러오는 중…</div>';
    if (view === 'knowledge') { await loadKnowledge(); renderKnowledge(); }
    else if (view === 'memory') { await loadMemory(); renderMemory(); }
    else if (view === 'teach') { await loadTaught(); renderTeach(); }
    else if (view === 'settings') { await loadModelStats(); if (state.config && state.config.desktop) await loadDesktopStatus(); renderSettings(); }
    else if (view === 'admin') { await loadAdmin(); renderAdmin(); }
  }

  function closeSidebar() {
    const sb = $('#sidebar'); if (sb) sb.classList.remove('open');
    const bd = $('#side-backdrop'); if (bd) bd.classList.add('hidden');
  }

  // --------------------------------------------------------------- 채팅
  function renderChatView() {
    renderConvList();
    const v = $('#view');
    v.innerHTML = `
      <div class="chat-scroll" id="chat-scroll"></div>
      <div class="composer-wrap">
        <div class="composer">
          <textarea id="chat-input" rows="1" placeholder="아무거나에게 물어보세요"></textarea>
          <button class="send" id="chat-send" aria-label="보내기" title="보내기">${ICON.send}</button>
        </div>
        <div class="composer-help"><span>Enter 전송 · Shift+Enter 줄바꿈 · /도움말</span></div>
      </div>`;
    renderMessages();
    const input = $('#chat-input');
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendMessage(input.value); }
    });
    input.addEventListener('input', () => {
      input.style.height = 'auto';
      input.style.height = Math.min(130, input.scrollHeight) + 'px';
      $('#chat-send').disabled = !input.value.trim() || state.sending;
    });
    $('#chat-send').addEventListener('click', () => sendMessage(input.value));
    $('#chat-send').disabled = true;
    if (!isMobile()) setTimeout(() => input.focus(), 30);
  }

  function isMobile() { return window.matchMedia('(max-width: 900px)').matches; }

  function thinkOpenFor(m, isLast) {
    return (m.id in state.thinkOpen) ? state.thinkOpen[m.id] : isLast;
  }

  function messageEl(m, isLast) {
    const enter = state.seen[m.id] ? '' : ' enter';
    if (m.role === 'user') {
      return `<div class="msg user${enter}" data-mid="${esc(m.id)}"><div class="bubble">${esc(m.text)}</div></div>`;
    }
    const srcText = m.source || SRC_LABEL[m.source_kind] || '';
    const liked = m.feedback === 'liked';
    const fixed = m.feedback === 'fixed';
    const steps = m.thinking || [];
    const showThink = steps.length > 0 && state.settings.show_thinking;
    const open = showThink && thinkOpenFor(m, isLast);
    const thinkLabel = `${open ? '생각 과정 접기' : '생각 과정 펼치기'} · 4단계`;
    const pendingBadge = m.taught_status === 'pending' ? '<span class="badge badge-amber ai-pending">승인 대기 중</span>' : '';
    const rowsHtml = showThink ? steps.map((s) => `<div class="think-row"><div class="k">${esc(s.icon || '')} ${esc(s.title)}</div><div class="v">${esc(s.detail)}</div></div>`).join('') : '';
    const thinkBox = showThink ? `<div class="think-box${open ? '' : ' collapsed'}" data-think="${esc(m.id)}"><div class="think-inner"><h4>생각 과정</h4>${rowsHtml}</div></div>` : '';
    const thinkBtn = showThink ? `<button class="act think-toggle${open ? ' on' : ''}" data-act="think" data-mid="${esc(m.id)}" aria-label="${thinkLabel}" title="${thinkLabel}" aria-expanded="${open}">${ICON.think}</button>` : '';
    return `<div class="msg ai${enter}" data-mid="${esc(m.id)}">
      <div class="bubble">${linkify(esc(m.text))}</div>
      <div class="actions">
        <button class="act" data-act="copy" data-mid="${esc(m.id)}" aria-label="복사" title="복사">${ICON.copy}</button>
        <button class="act${liked ? ' on' : ''}" data-act="like" data-mid="${esc(m.id)}" aria-label="${liked ? '좋아요 취소' : '좋아요'}" title="${liked ? '좋아요 취소' : '좋아요'}" aria-pressed="${liked}">${ICON.like}</button>
        <button class="act" data-act="fix" data-mid="${esc(m.id)}" aria-label="${fixed ? '다시 고쳐주기' : '고쳐주기'}" title="${fixed ? '다시 고쳐주기' : '고쳐주기'}">${ICON.fix}</button>
        ${thinkBtn}
        ${pendingBadge}
        ${srcText ? `<span class="ai-src" title="답변 출처">${esc(srcText)}</span>` : ''}
      </div>
      ${thinkBox}
    </div>`;
  }

  function renderMessages() {
    const sc = $('#chat-scroll');
    if (!sc) return;
    const msgs = state.messages || [];
    if (!msgs.length) {
      sc.innerHTML = `<div class="empty-chat">
        <div class="big">안녕하세요, 아무거나예요!</div>
        <p>외부 AI API 없이 직접 학습한 작은 신경망으로 대화해요.<br>이름·취향을 말해 주면 기억하고, 모르면 솔직하게 모른다고 말해요.</p>
        <div class="chips">
          <button class="chip-btn" data-say="안녕">안녕</button>
          <button class="chip-btn" data-say="내 이름은 패이드야">내 이름은 패이드야</button>
          <button class="chip-btn" data-say="고양이가 뭐야?">고양이가 뭐야?</button>
          <button class="chip-btn" data-say="12 곱하기 8은?">12 곱하기 8은?</button>
        </div>
      </div>`;
      return;
    }
    let lastAi = -1;
    msgs.forEach((m, i) => { if (m.role === 'ai') lastAi = i; });
    const typingHtml = state.sending
      ? '<div class="typing" id="typing" role="status" aria-label="아무거나가 생각 중이에요"><span class="typing-dots" aria-hidden="true"><i></i><i></i><i></i></span><span>아무거나가 생각 중이에요</span></div>'
      : '';
    sc.innerHTML = msgs.map((m, i) => messageEl(m, i === lastAi)).join('') + typingHtml;
    msgs.forEach((m) => { state.seen[m.id] = 1; });     // 방금 들어온 메시지만 등장 애니메이션(.enter)
    sc.scrollTop = sc.scrollHeight;
  }

  function updateMessageLocal(msg) {
    if (!msg) return;
    const i = state.messages.findIndex((m) => m.id === msg.id);
    if (i >= 0) state.messages[i] = Object.assign({}, state.messages[i], msg);
  }

  async function sendMessage(text) {
    text = (text || '').trim();
    if (!text || state.sending) return;
    state.sending = true;
    const input = $('#chat-input');
    if (input) { input.value = ''; input.style.height = 'auto'; }
    if ($('#chat-send')) $('#chat-send').disabled = true;
    const tempUser = { id: 'tmp-u-' + Date.now(), role: 'user', text };
    if (!state.conv) state.conv = { id: null, title: '새 대화', messages: [] };
    state.messages = state.messages.concat([tempUser]);
    renderMessages();
    const res = await api('/api/chat', { method: 'POST', body: { text, conv_id: state.conv.id || undefined } });
    state.sending = false;
    if (!res.ok) {
      state.messages = state.messages.filter((m) => m.id !== tempUser.id);
      renderMessages();
      toast(res.message || '답변을 받지 못했어요.', true);
      return;
    }
    state.conv.id = res.conv_id;
    rememberConv(res.conv_id);
    state.messages = state.messages.filter((m) => m.id !== tempUser.id).concat([res.user_message, res.ai_message]);
    if (res.taught) toast((state.config && state.config.desktop) ? '바로 배웠어요! 이제 이 PC의 아무거나가 이 답으로 대답해요.' : '승인 대기열에 올렸어요! 관리자가 승인하면 모두에게 공유돼요.');
    refreshConvs();
    renderMessages();
    if (res.conversation && res.conversation.title) state.conv.title = res.conversation.title;
    else {
      const c = state.convs.find((x) => x.id === res.conv_id);
      if (c) state.conv.title = c.title;
    }
  }

  async function openConv(cid) {
    const r = await api('/api/conversations/' + encodeURIComponent(cid));
    if (!r.ok) { toast(r.message || '대화를 불러오지 못했어요.', true); return; }
    state.conv = r.conversation;
    state.messages = r.conversation.messages || [];
    state.thinkOpen = {};
    state.seen = {};
    state.messages.forEach((m) => { state.seen[m.id] = 1; });   // 불러온 지난 대화는 다시 등장 애니메이션 없이
    rememberConv(cid);
    await setView('chat');
    renderConvList();
  }

  async function newConv() {
    state.conv = null; state.messages = []; state.thinkOpen = {}; state.seen = {};
    rememberConv(null);
    await setView('chat');
    renderConvList();
  }

  async function deleteConv(cid) {
    const r = await api('/api/conversations/' + encodeURIComponent(cid), { method: 'DELETE' });
    if (!r.ok) { toast(r.message || '지우지 못했어요.', true); return; }
    if (state.conv && state.conv.id === cid) { state.conv = null; state.messages = []; rememberConv(null); if (state.view === 'chat') renderMessages(); }
    await refreshConvs();
    toast('대화를 지웠어요.');
  }

  function findMsg(mid) { return state.messages.find((m) => m.id === mid); }

  async function doLike(mid) {
    if (!state.conv || !state.conv.id) return;
    const r = await api('/api/messages/' + encodeURIComponent(mid) + '/like', { method: 'POST', body: { conv_id: state.conv.id } });
    if (!r.ok) { toast(r.message || '좋아요를 저장하지 못했어요.', true); return; }
    updateMessageLocal(r.message);
    renderMessages();
    toast(r.note || '좋아요!');
  }

  function openFixModal(mid) {
    const m = findMsg(mid);
    if (!m) return;
    const desktopFix = !!(state.config && state.config.desktop);
    openModal(`<h3>답변 고쳐주기</h3>
      <p>${desktopFix ? '바른 답을 적으면 이 PC의 아무거나가 바로 배워요.' : '바른 답을 적으면 승인 대기열에 올라가요. 관리자가 승인하면 모든 사용자에게 이 답으로 공유돼요.'} (질문과 답 합쳐 120자 이하)</p>
      <textarea class="textarea" id="fix-answer" maxlength="110">${esc(m.text)}</textarea>
      <div class="modal-ops"><button class="btn btn-subtle" data-close="1">취소</button><button class="btn btn-primary" id="fix-submit">${desktopFix ? '고치기' : '승인 요청하기'}</button></div>`);
    $('#fix-submit').addEventListener('click', async () => {
      const answer = $('#fix-answer').value.trim();
      if (!answer) { toast('고칠 답을 적어 주세요.', true); return; }
      const r = await api('/api/messages/' + encodeURIComponent(mid) + '/fix', { method: 'POST', body: { conv_id: state.conv.id, answer } });
      if (!r.ok) { toast(r.message || '고치지 못했어요.', true); return; }
      closeModal();
      updateMessageLocal(r.message);
      renderMessages();
      toast(r.note || '고친 답을 올렸어요!');
    });
  }

  async function doCopy(mid) {
    const m = findMsg(mid);
    if (!m) return;
    try {
      await navigator.clipboard.writeText(m.text);
      toast('답변을 복사했어요.');
    } catch (e) {
      const ta = document.createElement('textarea'); ta.value = m.text; document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); toast('답변을 복사했어요.'); } catch (e2) { toast('복사하지 못했어요.', true); }
      ta.remove();
    }
  }

  // --------------------------------------------------------------- 지식 창고
  async function loadKnowledge() {
    const r = await api('/api/knowledge');
    if (r.ok) state.knowledge = r.entries || [];
  }

  function renderKnowledge() {
    const aw = !!state.settings.auto_wiki;
    const isAdmin = state.user && state.user.isAdmin;
    const cards = state.knowledge.length ? state.knowledge.map((k) => `
      <div class="row-card kb-item">
        <div class="grow">
          <div class="kb-head"><span class="kchip" style="background:transparent;color:var(--text2);padding:0;font-size:15px">▤</span><span class="kb-title">${esc(k.title)}</span><span class="muted" style="font-size:11.5px">저장된 지식 · ${esc(fmtDate(k.fetched))}</span></div>
          <div class="kb-body">${esc(k.text || '')}</div>
          ${k.url ? `<a class="kb-src" href="${esc(k.url)}" target="_blank" rel="noopener">출처: ${esc(k.url)}</a>` : ''}
        </div>
        ${isAdmin ? `<div class="ops"><button class="btn btn-sm btn-ghost" style="color:var(--red)" data-kdel="${esc(k.title)}">잊어버리기(공용)</button></div>` : ''}
      </div>`).join('') : '<div class="card muted" style="text-align:center;padding:28px">아직 저장된 지식이 없어요. 위에서 주제를 검색해 공용 지식 창고에 채워 보세요.</div>';
    $('#view').innerHTML = `
      <div class="form-row">
        <div class="grow"><input class="input" id="kb-q" placeholder="위키백과에서 새로 찾을 주제 (예: 블랙홀, 세종대왕)"></div>
        <button class="btn btn-primary" id="kb-search">검색해서 배우기</button>
        <label class="set-ctrl" style="cursor:pointer" title="자동 위키 검색"><span class="switch${aw ? ' on' : ''}" id="sw-autowiki-kb" data-set="auto_wiki"></span><span style="font-size:12.5px;font-weight:700">자동 위키 검색</span></label>
      </div>
      <div class="section-label"><span>저장된 공용 지식 · ${state.knowledge.length}개</span><span class="muted" style="font-weight:600">모든 계정이 함께 배워요 · 한국어 위키백과 TextExtracts</span></div>
      <div class="list">${cards}</div>`;
    $('#kb-search').addEventListener('click', searchWiki);
    $('#kb-q').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) searchWiki(); });
    $$('[data-kdel]').forEach((b) => b.addEventListener('click', async () => {
      const r = await api('/api/knowledge/' + encodeURIComponent(b.dataset.kdel), { method: 'DELETE' });
      if (!r.ok) { toast(r.message || '지우지 못했어요.', true); return; }
      toast('공용 지식에서 지웠어요.');
      await loadKnowledge(); renderKnowledge();
    }));
    bindSwitches();
  }

  async function searchWiki() {
    const q = ($('#kb-q').value || '').trim();
    if (!q) { toast('찾을 주제를 적어 주세요.', true); return; }
    const btn = $('#kb-search'); btn.disabled = true; btn.textContent = '찾는 중…';
    const r = await api('/api/knowledge/search', { method: 'POST', body: { topic: q } });
    btn.disabled = false; btn.textContent = '검색해서 배우기';
    if (!r.ok) { toast(r.message || '찾지 못했어요.', true, 4200); return; }
    toast(`'${r.entry.title}' 문서를 배워 공용 지식에 저장했어요!`);
    $('#kb-q').value = '';
    await loadKnowledge(); renderKnowledge();
  }

  // --------------------------------------------------------------- 기억 창고
  async function loadMemory() {
    const r = await api('/api/memory');
    if (r.ok) state.memory = r.entries || [];
  }

  function renderMemory() {
    const cards = state.memory.length ? state.memory.map((e) => `
      <div class="row-card">
        <div class="grow">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap"><span class="kchip">${esc(e.key)}</span><span style="font-size:15px;font-weight:800">${esc(e.value)}</span></div>
          <div class="meta">${e.source === 'auto' ? '대화에서 자동으로 기억' : '직접 추가'} · ${esc(fmtDate(e.updated))} · ${Number(e.count || 1)}회 확인</div>
        </div>
        <div class="ops"><button class="btn btn-sm btn-ghost" style="color:var(--red)" data-mdel="${esc(e.id)}">삭제</button><button class="btn btn-sm btn-ghost" style="color:var(--accent-text)" data-medit="${esc(e.id)}">수정</button></div>
      </div>`).join('') : '<div class="card muted" style="text-align:center;padding:28px">아직 기억하고 있는 게 없어요. 대화에서 "내 이름은 ○○야"처럼 말하거나 위에서 직접 추가해 보세요.</div>';
    $('#view').innerHTML = `
      <div class="form-row">
        <div class="grow"><input class="input" id="mem-k" placeholder="항목 (예: 좋아하는 것)" maxlength="20"></div>
        <div class="grow"><input class="input" id="mem-v" placeholder="내용 (예: 딸기)" maxlength="40"></div>
        <button class="btn btn-primary" id="mem-add">＋ 기억 추가</button>
      </div>
      <div class="section-label"><span>내 기억 · ${state.memory.length}개</span><span class="muted" style="font-weight:600">이 계정에만 저장 · 다른 계정과 섞이지 않아요</span></div>
      <div class="list">${cards}</div>`;
    $('#mem-add').addEventListener('click', async () => {
      const key = $('#mem-k').value.trim(), value = $('#mem-v').value.trim();
      if (!key || !value) { toast('항목과 내용을 모두 적어 주세요.', true); return; }
      const r = await api('/api/memory', { method: 'POST', body: { key, value } });
      if (!r.ok) { toast(r.message || '저장하지 못했어요.', true); return; }
      $('#mem-k').value = ''; $('#mem-v').value = '';
      toast('기억해 둘게요: ' + key + ' = ' + value);
      await loadMemory(); renderMemory();
    });
    $$('[data-mdel]').forEach((b) => b.addEventListener('click', async () => {
      const r = await api('/api/memory/' + encodeURIComponent(b.dataset.mdel), { method: 'DELETE' });
      if (!r.ok) { toast(r.message || '지우지 못했어요.', true); return; }
      await loadMemory(); renderMemory(); toast('기억에서 지웠어요.');
    }));
    $$('[data-medit]').forEach((b) => b.addEventListener('click', () => {
      const e = state.memory.find((x) => x.id === b.dataset.medit); if (!e) return;
      openModal(`<h3>기억 수정</h3><p>항목과 내용을 고쳐 주세요.</p>
        <label class="field-label">항목</label><input class="input" id="edit-k" value="${esc(e.key)}" maxlength="20">
        <label class="field-label">내용</label><input class="input" id="edit-v" value="${esc(e.value)}" maxlength="40">
        <div class="modal-ops"><button class="btn btn-subtle" data-close="1">취소</button><button class="btn btn-primary" id="edit-save">저장</button></div>`);
      $('#edit-save').addEventListener('click', async () => {
        const r = await api('/api/memory/' + encodeURIComponent(e.id), { method: 'PUT', body: { key: $('#edit-k').value.trim(), value: $('#edit-v').value.trim() } });
        if (!r.ok) { toast(r.message || '수정하지 못했어요.', true); return; }
        closeModal(); await loadMemory(); renderMemory(); toast('기억을 고쳤어요.');
      });
    }));
  }

  // --------------------------------------------------------------- 가르치기
  async function loadTaught() {
    const r = await api('/api/taught');
    if (r.ok) state.taught = { approved: r.approved || [], mine: r.mine || [], counts: r.counts || {} };
  }

  function renderTeach() {
    const mine = state.taught.mine || [], approved = state.taught.approved || [];
    const isAdmin = state.user && state.user.isAdmin;
    const desk = !!(state.config && state.config.desktop);
    const mineCards = mine.length ? mine.map((t) => {
      const st = STATUS_LABEL[t.status] || ['대기', 'badge-gray'];
      return `<div class="row-card">
        <div class="grow">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap"><span class="q">Q. ${esc(t.q)}</span><span class="badge ${st[1]}">${st[0]}</span><span class="badge badge-gray">${esc(KIND_LABEL[t.kind] || t.kind)}</span></div>
          <div class="a">A. ${esc(t.a)}</div>
          <div class="meta">${esc(relTime(t.updated_at))} · ${t.status === 'approved' ? (desk ? '이 PC에 저장되어 바로 반영돼요' : '모든 사용자에게 공유 중') : t.status === 'pending' ? '관리자 승인을 기다리는 중' : '관리자가 반려했어요'}</div>
        </div>
        <div class="ops">${t.status !== 'approved' ? `<button class="btn btn-sm btn-ghost" style="color:var(--red)" data-withdraw="${esc(t.id)}">내리기</button>` : ''}</div>
      </div>`;
    }).join('') : `<div class="card muted" style="text-align:center;padding:22px">아직 올린 가르침이 없어요. 위에서 질문과 답을 적어 ${desk ? '저장해 보세요.' : '승인을 요청해 보세요.'}</div>`;
    const approvedCards = approved.length ? approved.map((t) => `
      <div class="row-card">
        <div class="grow">
          <div class="q">Q. ${esc(t.q)}</div>
          <div class="a">A. ${esc(t.a)}</div>
          <div class="meta">${esc(t.author || '익명')} · ${esc(fmtDate(t.updated_at))} · 승인됨</div>
        </div>
        ${isAdmin ? `<div class="ops"><button class="btn btn-sm btn-ghost" style="color:var(--red)" data-adm-del="${esc(t.id)}">삭제(공용)</button></div>` : ''}
      </div>`).join('') : '<div class="card muted" style="text-align:center;padding:22px">아직 승인된 공용 가르침이 없어요.</div>';
    $('#view').innerHTML = `
      <div class="card">
        <label class="field-label" for="teach-q">질문</label>
        <input class="input" id="teach-q" placeholder="예: 아무거나의 장점은?" maxlength="60">
        <label class="field-label" for="teach-a">답변</label>
        <textarea class="textarea" id="teach-a" placeholder="예: 100% 내 컴퓨터에서 직접 학습하고, 모르면 솔직하게 말해요." maxlength="110"></textarea>
        <div class="row-between" style="margin-top:12px">
          <button class="btn btn-primary" id="teach-save">${desk ? '저장하고 바로 배우기' : '저장하고 승인 요청'}</button>
          <span class="muted" style="font-size:11.5px">${desk ? '합쳐서 120자 이하 · 저장하면 이 PC의 아무거나가 바로 배워요' : '합쳐서 120자 이하 · 승인되면 모든 계정에 공유돼요'}</span>
        </div>
      </div>
      <div class="section-label"><span>내가 올린 가르침 · ${mine.length}개 (승인 대기 ${(state.taught.counts && state.taught.counts.minePending) || 0})</span><span class="muted" style="font-weight:600">승인 대기 중 · 승인됨 · 반려됨</span></div>
      <div class="list">${mineCards}</div>
      <div class="section-label"><span>공유로 승인된 가르침 · ${approved.length}쌍</span><span class="muted" style="font-weight:600">모든 계정(웹·Windows)이 함께 배워요</span></div>
      <div class="list">${approvedCards}</div>`;
    $('#teach-save').addEventListener('click', async () => {
      const q = $('#teach-q').value.trim(), a = $('#teach-a').value.trim();
      if (!q || !a) { toast('질문과 답을 모두 적어 주세요.', true); return; }
      if (q.length + a.length > 120) { toast('질문과 답을 합쳐 120자 이하로 적어 주세요.', true); return; }
      const r = await api('/api/teach', { method: 'POST', body: { q, a } });
      if (!r.ok) { toast(r.message || '올리지 못했어요.', true); return; }
      $('#teach-q').value = ''; $('#teach-a').value = '';
      toast(r.message || '승인 대기열에 올렸어요!');
      await loadTaught(); renderTeach();
    });
    $$('[data-withdraw]').forEach((b) => b.addEventListener('click', async () => {
      const r = await api('/api/taught/' + encodeURIComponent(b.dataset.withdraw), { method: 'DELETE' });
      if (!r.ok) { toast(r.message || '내리지 못했어요.', true); return; }
      toast('올린 가르침을 내렸어요.'); await loadTaught(); renderTeach();
    }));
    $$('[data-adm-del]').forEach((b) => b.addEventListener('click', async () => {
      const r = await api('/api/admin/taught/' + encodeURIComponent(b.dataset.admDel), { method: 'DELETE' });
      if (!r.ok) { toast(r.message || '삭제하지 못했어요.', true); return; }
      toast('공용 가르침을 삭제했어요.'); await loadTaught(); renderTeach();
    }));
  }

  // --------------------------------------------------------------- 설정
  async function loadModelStats() {
    const h = await api('/healthz');
    if (h && h.status === 'ok') state.health = h;
    try {
      const r = await api('/api/admin/stats');
      if (r.ok && r._status === 200) { state.models = r; return; }
    } catch (e) { /* ignore */ }
    const t = await api('/api/shared/taught');
    state.models = state.models || {};
    if (t.ok) state.models.taughtApproved = t.count;
  }

  async function loadDesktopStatus() {
    const r = await api('/api/desktop/status');
    if (r && r.ok) state.desktopStatus = r;
  }

  function renderSettings() {
    const s = state.settings, c = state.config || {}, m = (c.model || {});
    const u = state.user;
    const ds = state.desktopStatus || {};
    const taught = (state.taught.counts && state.taught.counts.approved) || (state.models && state.models.taughtApproved) || 0;
    const rss = (state.models && state.models.rss_mb) || (state.health && state.health.rss_mb) || '-';
    const paramsM = m.params ? (m.params / 1000000).toFixed(2) : '2.05';
    const corpus = Number(c.corpusCount || 11823).toLocaleString();
    const starter = Number(c.starterCount || 670);
    const provLabel = u.provider === 'google' ? 'Google' : u.provider === 'discord' ? 'Discord' : '로컬';
    const provClass = u.provider === 'google' ? 'google' : u.provider === 'discord' ? 'discord' : 'local';
    const row = (key, title, desc, ctrl) => `<div class="set-row"><div class="grow"><div class="t">${title}</div><div class="d">${desc}</div></div><div class="set-ctrl">${ctrl}</div></div>`;
    const sw = (key, on) => `<button class="switch${on ? ' on' : ''}" data-set="${key}" role="switch" aria-checked="${on}"></button>`;

    $('#view').innerHTML = `
      <div class="set-section">대화</div>
      <div class="card">
        ${row('young_kk', '영크크 모드', "켜면 ㅋㅋ·ㅎㅎ·ㅠㅠ 같은 초성 리액션과 발랄한 카톡 말투로 답해요. 끄면 차분한 존댓말로 답해요.", sw('young_kk', s.young_kk))}
        ${row('auto_wiki', '자동 위키 검색', "'○○이 뭐야?' 질문의 주제어를 한국어 위키백과로 보내 찾아 저장해요. 끄면 저장된 지식만 써요.", sw('auto_wiki', s.auto_wiki))}
        ${row('show_thinking', '생각 과정 표시', "답변 아래에 '생각 과정 보기' 버튼을 보여줘요. 끄면 접힌 채로 답만 보여요.", sw('show_thinking', s.show_thinking))}
        ${row('temperature', '창의성 (생성 온도)', '0이면 늘 같은 답, 높을수록 다양하지만 조금 어색해질 수 있어요 (0 ~ 1.2)', `<input type="range" class="slider" id="sl-temp" min="0" max="1.2" step="0.05" value="${Number(s.temperature)}"><span class="val" id="val-temp">${Number(s.temperature).toFixed(1)}</span>`)}
      </div>

      <div class="set-section">모양</div>
      <div class="card">
        <div class="set-row"><div class="grow"><div class="t">테마</div><div class="d">밝고 부드러운 라이트 모드(기본) 또는 어두운 다크 모드</div></div>
          <div class="set-ctrl"><div class="seg" id="seg-theme"><button data-theme-set="dark" class="${s.theme === 'dark' ? 'on' : ''}">○ 다크</button><button data-theme-set="light" class="${s.theme !== 'dark' ? 'on' : ''}">● 라이트</button></div></div></div>
        ${row('font_size', '글자 크기', `지금 ${Number(s.font_size)}pt · 대화와 메뉴 글자가 함께 커져요`, `<input type="range" class="slider" id="sl-font" min="10" max="18" step="1" value="${Number(s.font_size)}"><span class="val" id="val-font">${Number(s.font_size)}pt</span>`)}
      </div>

      <div class="set-section">두뇌 (자체 학습 모델)</div>
      <div class="card">
        <div class="model-title">아무거나 v2 (Anything) · 직접 학습한 글자 단위 GPT</div>
        <div class="model-line">글자 ${Number(m.chars || 1275).toLocaleString()}자 · 파라미터 ${paramsM}M · 파일 ${m.size_mb || '7.8'}MB · 기본 대화 ${corpus}쌍 + 기본 자료 ${starter}쌍 + 공유로 승인된 가르침 ${taught}쌍</div>
        <div class="model-line muted">공용 두뇌 · 모든 계정이 함께 씀 · 외부 AI API 0% · 남이 학습한 가중치 0% · 서버 CPU NumPy 추론 (RSS ${esc(String(rss))}MB)</div>
        <div class="model-bar"><i></i></div>
        <div class="btn-row"><button class="btn btn-primary" id="set-teach">가르치기 창 열기</button><button class="btn btn-subtle" id="set-sync">공유 지식 새로고침</button></div>
        <div class="model-line muted" style="margin-top:10px">웹 서버(무료 512MB)에서는 '다시 학습하기' 대신 <b>승인된 가르침</b>으로 공용 두뇌가 자라요. Windows 데스크톱 앱에서는 '지금 다시 학습하기'를 그대로 쓸 수 있어요.</div>
      </div>

      ${c.desktop ? `<div class="set-section">데스크톱 앱</div>
      <div class="card">
        <div class="model-title">아무거나 v3.0 · 웹 엔진 UI (무깜빡임 · 애니메이션)</div>
        <div class="model-line">내 PC의 로컬 서버${ds.url ? ` (${esc(ds.url)})` : ''}에서 돌고, 화면은 Edge/Chrome 앱 창(HTML/CSS/JS)으로 그려요. tkinter 없이 부드럽게 60fps로 움직여요.</div>
        <div class="model-line muted">${ds.online ? '● 온라인 — 공용 서버(amugeona.onrender.com)와 동기화할 수 있어요' : '○ 오프라인 — 이 PC에 저장된 기억과 지식만으로도 그대로 동작해요'}${ds.lastSync ? ' · 마지막 동기화 ' + esc(String(ds.lastSync).replace('T', ' ')) : ''}${ds.updateAvailable ? ' · 새 버전(' + esc(ds.remoteVersion || '') + ') 있어요' : ''}</div>
        <div class="btn-row" style="margin-top:10px"><button class="btn btn-primary" id="desk-sync">공용 가르침·지식 동기화</button></div>
        ${ds.dataDir ? `<div class="model-line muted" style="margin-top:10px">데이터 폴더: ${esc(ds.dataDir)}</div>` : ''}
      </div>` : ''}

      <div class="set-section">계정 · 로그인</div>
      <div class="card">
        <div class="acct-big"><div class="avatar">${u.picture ? `<img src="${esc(u.picture)}" alt="">` : esc((u.name || '?').slice(0, 1))}</div>
          <div><div class="nm">${esc(u.name)}<span class="prov ${provClass}">${provLabel}</span></div><div class="sub">${u.email ? esc(u.email) + ' · ' : ''}${u.provider === 'local' ? '로컬 계정 (아이디·비밀번호, 비밀번호는 해시로만 보관)' : provLabel + ' OAuth2 계정'} · 사용량 제한 0</div></div>
          <button class="btn btn-subtle btn-sm" id="btn-logout2" style="margin-left:auto">로그아웃</button></div>
        ${c.desktop ? `<p class="oauth-hint" style="margin-top:12px">🔒 로컬 데스크톱 모드 — 계정·대화·기억·지식이 이 PC에만 저장되고 바깥으로 보내지 않아요. 가르친 답도 이 PC에서 바로 반영돼요.</p>` : `<div class="oauth-sep"><span>다른 계정으로 로그인</span></div>
        <div class="oauth-btn google" data-oauth="google" role="button" tabindex="0" style="cursor:pointer">${GOOGLE_SVG}<span>Google로 로그인</span>${c.googleLoginEnabled ? '' : '<span class="soon">설정 대기 중</span>'}</div>
        <p class="oauth-hint">${esc(c.googleHint || '')}</p>
        <div class="oauth-btn discord" data-oauth="discord" role="button" tabindex="0" style="cursor:pointer">${DISCORD_SVG}<span>Discord로 로그인</span>${c.discordLoginEnabled ? '' : '<span class="soon">설정 대기 중</span>'}</div>
        <p class="oauth-hint">${esc(c.discordHint || '')}</p>
        <p class="oauth-hint">로그인 키가 꺼져 있어도 로컬 계정은 바로 쓸 수 있어요. 키를 켜는 방법은 <b>OAUTH_SETUP.md</b>에 정리되어 있어요.</p>`}
      </div>`;
    bindSwitches();
    bindOAuthButtons();
    const dSync = $('#desk-sync');
    if (dSync) dSync.addEventListener('click', async () => {
      dSync.disabled = true;
      const r = await api('/api/desktop/sync', { method: 'POST', body: {} });
      dSync.disabled = false;
      if (!r.ok) toast(r.message || '지금은 오프라인이에요. 인터넷이 될 때 다시 시도해 주세요.', true, 4200);
      else toast(`공용 가르침 ${r.taught}쌍 · 지식 ${r.knowledge}개를 받았어요.`);
      await loadDesktopStatus(); renderSettings();
    });
    const logout = async () => { await api('/api/auth/logout', { method: 'POST' }); state.user = null; state.conv = null; state.messages = []; showLogin(); };
    $('#btn-logout2').addEventListener('click', logout);
    $$('[data-theme-set]').forEach((b) => b.addEventListener('click', () => saveSetting('theme', b.dataset.themeSet)));
    const st = $('#sl-temp');
    st.addEventListener('input', () => { $('#val-temp').textContent = Number(st.value).toFixed(1); });
    st.addEventListener('change', () => saveSetting('temperature', Number(st.value)));
    const sf = $('#sl-font');
    sf.addEventListener('input', () => { $('#val-font').textContent = sf.value + 'pt'; document.documentElement.style.setProperty('--fs-chat', (Number(sf.value) * 1.2).toFixed(1) + 'px'); });
    sf.addEventListener('change', () => saveSetting('font_size', Number(sf.value)));
    $('#set-teach').addEventListener('click', () => setView('teach'));
    $('#set-sync').addEventListener('click', async () => {
      const r = await api('/api/shared/sync');
      if (!r.ok) { toast('동기화하지 못했어요.', true); return; }
      toast(`공용 지식을 새로 받았어요 · 승인된 가르침 ${r.counts.taught}쌍 · 지식 ${r.counts.knowledge}개`);
    });
  }

  async function saveSetting(key, value) {
    state.settings[key] = value;
    applySettings();
    const r = await api('/api/settings', { method: 'POST', body: { [key]: value } });
    if (r.ok && r.settings) { state.settings = r.settings; applySettings(); }
    else toast(r.message || '설정을 저장하지 못했어요.', true);
    if (state.view === 'settings' && (key === 'theme' || key === 'font_size')) renderSettings();
    if (state.view === 'chat') renderMessages();
  }

  function bindSwitches() {
    $$('.switch[data-set]').forEach((sw) => {
      sw.addEventListener('click', () => {
        const key = sw.dataset.set;
        const next = !state.settings[key];
        sw.classList.toggle('on', next);
        sw.setAttribute('aria-checked', String(next));
        saveSetting(key, next);
      });
    });
  }

  function bindOAuthButtons() {
    $$('[data-oauth]').forEach((b) => b.addEventListener('click', () => startOAuth(b.dataset.oauth)));
  }

  // --------------------------------------------------------------- 관리자
  async function loadAdmin() {
    if (!state.user || !state.user.isAdmin) return;
    const r = await api('/api/admin/queue?status=' + encodeURIComponent(state.admin.status || 'pending'));
    if (r.ok) state.admin = { status: state.admin.status || 'pending', items: r.items || [], counts: r.counts || {} };
    const s = await api('/api/admin/stats');
    if (s.ok) state.admin.stats = s;
    renderNav();
  }

  function renderAdmin() {
    const u = state.user, c = state.config || {};
    if (!u.isAdmin) {
      const tokenNote = c.adminTokenEnabled
        ? '관리자 토큰(ADMIN_TOKEN)을 입력하면 승인 대기열을 열 수 있어요.'
        : '서버에 ADMIN_TOKEN 환경변수가 아직 설정되지 않았어요. Render Environment에 ADMIN_TOKEN(또는 ADMIN_EMAILS)을 넣으면 여기서 승인 패널을 쓸 수 있어요.';
      $('#view').innerHTML = `<div class="card lock-card"><div class="lock-ico">🔒</div><h3>관리자 승인 패널</h3><p>${esc(tokenNote)}</p>
        ${c.adminTokenEnabled ? `<input class="input" id="adm-token" type="password" placeholder="관리자 토큰" autocomplete="off"><div style="margin-top:12px"><button class="btn btn-primary" id="adm-unlock">잠금 해제</button></div>` : '<p class="muted" style="font-size:11.5px">ADMIN_EMAILS에 등록된 이름·이메일로 로그인하면 자동으로 관리자가 돼요.</p>'}
      </div>`;
      const btn = $('#adm-unlock');
      if (btn) btn.addEventListener('click', async () => {
        const r = await api('/api/admin/unlock', { method: 'POST', body: { token: $('#adm-token').value } });
        if (!r.ok) { toast(r.message || '잠금을 풀지 못했어요.', true); return; }
        state.user.isAdmin = true; toast('관리자 잠금을 풀었어요!'); await loadAdmin(); renderAdmin();
      });
      return;
    }
    const a = state.admin, cnt = a.counts || {};
    const tabs = [['pending', '승인 대기'], ['approved', '승인됨'], ['rejected', '반려됨'], ['all', '전체']].map(([k, label]) =>
      `<button class="tab${a.status === k ? ' on' : ''}" data-tab="${k}">${label}${cnt[k] !== undefined ? `<span class="cnt">${cnt[k]}</span>` : ''}</button>`).join('');
    const items = (a.items || []).length ? a.items.map((t) => {
      const st = STATUS_LABEL[t.status] || ['대기', 'badge-gray'];
      return `<div class="row-card">
        <div class="grow">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap"><span class="q">Q. ${esc(t.q)}</span><span class="badge ${st[1]}">${st[0]}</span><span class="badge badge-gray">${esc(KIND_LABEL[t.kind] || t.kind)}</span></div>
          <div class="a">A. ${esc(t.a)}</div>
          <div class="meta">${esc(t.author || '익명')} · ${esc(relTime(t.updated_at))}${t.decided_by ? ' · 처리: ' + esc(t.decided_by) : ''}</div>
        </div>
        <div class="ops">
          ${t.status !== 'approved' ? `<button class="btn btn-sm btn-green" data-approve="${esc(t.id)}">승인</button>` : ''}
          ${t.status !== 'rejected' ? `<button class="btn btn-sm btn-amber" data-reject="${esc(t.id)}">반려</button>` : ''}
          <button class="btn btn-sm btn-danger" data-remove="${esc(t.id)}">삭제</button>
        </div>
      </div>`;
    }).join('') : `<div class="card muted" style="text-align:center;padding:30px">${{ pending: '승인을 기다리는 가르침이 없어요.', approved: '아직 승인된 가르침이 없어요.', rejected: '반려된 가르침이 없어요.', all: '아직 올라온 가르침이 없어요.' }[a.status] || '비어 있어요.'}</div>`;
    const s = a.stats || {};
    $('#view').innerHTML = `
      <div class="card" style="padding:12px 16px;display:flex;gap:16px;flex-wrap:wrap;font-size:12.5px;color:var(--text2)">
        <span>👤 사용자 <b>${s.users != null ? s.users : '-'}</b></span><span>💬 대화 <b>${s.conversations != null ? s.conversations : '-'}</b></span><span>🧠 메시지 <b>${s.messages != null ? s.messages : '-'}</b></span>
        <span>📚 공용 가르침 <b>${(s.taught && s.taught.approved != null) ? s.taught.approved : '-'}</b>쌍</span><span>📖 지식 <b>${s.knowledge != null ? s.knowledge : '-'}</b>개</span><span>🗄 저장소 <b>${esc(s.store || c.store || '')}</b></span><span>⚙️ ${esc(s.engine || 'numpy')} · RSS ${esc(String(s.rss_mb != null ? s.rss_mb : '-'))}MB</span>
      </div>
      <div style="height:12px"></div>
      <div class="tabs">${tabs}</div>
      <div class="list">${items}</div>`;
    $$('[data-tab]').forEach((b) => b.addEventListener('click', async () => { state.admin.status = b.dataset.tab; await loadAdmin(); renderAdmin(); }));
    $$('[data-approve]').forEach((b) => b.addEventListener('click', () => adminAct(b.dataset.approve, 'approve')));
    $$('[data-reject]').forEach((b) => b.addEventListener('click', () => adminAct(b.dataset.reject, 'reject')));
    $$('[data-remove]').forEach((b) => b.addEventListener('click', async () => {
      const r = await api('/api/admin/taught/' + encodeURIComponent(b.dataset.remove), { method: 'DELETE' });
      if (!r.ok) { toast(r.message || '삭제하지 못했어요.', true); return; }
      toast(r.message || '삭제했어요.'); await loadAdmin(); renderAdmin();
    }));
  }

  async function adminAct(id, action) {
    const r = await api('/api/admin/taught/' + encodeURIComponent(id) + '/' + action, { method: 'POST', body: {} });
    if (!r.ok) { toast(r.message || '처리하지 못했어요.', true); return; }
    toast(r.message || '처리했어요.');
    await loadAdmin(); renderAdmin();
  }

  // --------------------------------------------------------------- 모달
  function openModal(html) {
    const root = $('#modal-root');
    root.innerHTML = `<div class="modal-bg"><div class="modal">${html}</div></div>`;
    root.querySelector('.modal-bg').addEventListener('click', (e) => { if (e.target.classList.contains('modal-bg')) closeModal(); });
    $$('[data-close]', root).forEach((b) => b.addEventListener('click', closeModal));
  }
  function closeModal() { $('#modal-root').innerHTML = ''; }

  // --------------------------------------------------------------- 전역 이벤트
  function bindGlobal() {
    $('#btn-auth').addEventListener('click', submitAuth);
    $('#btn-mode').addEventListener('click', () => setAuthMode(state.authMode === 'login' ? 'signup' : 'login'));
    ['in-name', 'in-pw', 'in-pw2'].forEach((id) => {
      $('#' + id).addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); submitAuth(); } });
    });
    $('#btn-google').addEventListener('click', () => startOAuth('google'));
    $('#btn-discord').addEventListener('click', () => startOAuth('discord'));
    $('#sw-remember').addEventListener('click', () => $('#sw-remember').classList.toggle('on'));

    $('#btn-new').addEventListener('click', newConv);
    $('#btn-new-top').addEventListener('click', newConv);
    $('#btn-quick').addEventListener('click', (e) => { e.stopPropagation(); toggleQuickMenu(); });
    $('#quick-menu').addEventListener('click', (e) => {
      const nav = e.target.closest('[data-quick-view]');
      if (nav) { toggleQuickMenu(false); setView(nav.dataset.quickView); return; }
      const th = e.target.closest('[data-quick-theme]');
      if (th) { toggleQuickMenu(false); saveSetting('theme', (state.settings && state.settings.theme === 'dark') ? 'light' : 'dark'); }
    });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('#quick-menu') && !e.target.closest('#btn-quick')) toggleQuickMenu(false);
    });
    $('#btn-menu').addEventListener('click', () => {
      if (isMobile()) {
        const sb = $('#sidebar'); const open = sb.classList.toggle('open');
        $('#side-backdrop').classList.toggle('hidden', !open);
      } else {
        $('#app').classList.toggle('side-collapsed');
      }
    });
    $('#side-backdrop').addEventListener('click', closeSidebar);

    $('#conv-list').addEventListener('click', (e) => {
      const del = e.target.closest('[data-del]');
      if (del) { e.stopPropagation(); deleteConv(del.dataset.del); return; }
      const item = e.target.closest('[data-cid]');
      if (item) openConv(item.dataset.cid);
    });
    $('#nav').addEventListener('click', (e) => {
      const b = e.target.closest('[data-view]');
      if (b) setView(b.dataset.view);
    });
    $('#account-chip').addEventListener('click', async (e) => {
      if (e.target.id === 'btn-logout') {
        await api('/api/auth/logout', { method: 'POST' });
        state.user = null; state.conv = null; state.messages = [];
        showLogin();
      }
    });
    $('#view').addEventListener('click', (e) => {
      const say = e.target.closest('[data-say]');
      if (say) { sendMessage(say.dataset.say); return; }
      const act = e.target.closest('[data-act]');
      if (!act) return;
      const mid = act.dataset.mid;
      if (act.dataset.act === 'like') doLike(mid);
      else if (act.dataset.act === 'fix') openFixModal(mid);
      else if (act.dataset.act === 'copy') doCopy(mid);
      else if (act.dataset.act === 'think') {
        const m = findMsg(mid); if (!m) return;
        const msgs = state.messages; let lastAi = -1; msgs.forEach((x, i) => { if (x.role === 'ai') lastAi = i; });
        const cur = (mid in state.thinkOpen) ? state.thinkOpen[mid] : (msgs[lastAi] && msgs[lastAi].id === mid);
        state.thinkOpen[mid] = !cur;
        // DOM 을 다시 그리지 않고 클래스만 바꿔 CSS 아코디언 전환이 끊기지 않게 함
        const box = $$('.think-box').find((b) => b.dataset.think === mid);
        if (box) {
          box.classList.toggle('collapsed', cur);
          act.classList.toggle('on', !cur);
          const lbl = `${!cur ? '생각 과정 접기' : '생각 과정 펼치기'} · 4단계`;
          act.setAttribute('aria-label', lbl); act.setAttribute('title', lbl); act.setAttribute('aria-expanded', String(!cur));
        } else {
          renderMessages();
        }
      }
    });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { closeModal(); toggleQuickMenu(false); } });
  }

  // --------------------------------------------------------------- 시작
  function setupDesktopHeartbeat() {
    // 로컬 데스크톱(v3): 창이 살아 있는 동안 하트비트를 보내고, 창을 닫으면 로컬 서버가 스스로 정리돼요.
    document.title = '아무거나';
    const beat = () => { try { fetch('/api/desktop/heartbeat', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Desktop': '1' }, body: '{}', keepalive: true }).then((r) => r.text()).catch(() => {}); } catch (e) { /* ignore */ } };
    beat();
    setInterval(beat, 5000);
    window.addEventListener('pagehide', () => { try { navigator.sendBeacon('/api/desktop/bye?desktop=1', new Blob(['{}'], { type: 'application/json' })); } catch (e) { /* ignore */ } });
  }

  async function boot() {
    bindGlobal();
    state.config = await api('/api/config');
    if (!state.config || !state.config.ok && !state.config.app) state.config = state.config || {};
    if (state.config && state.config.desktop) setupDesktopHeartbeat();
    handleAuthParams();
    const me = await api('/api/auth/me');
    if (me && me.user) { state.user = me.user; await enterApp(); }
    else showLogin();
    window.__anything = state;   // 디버그·테스트용
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
