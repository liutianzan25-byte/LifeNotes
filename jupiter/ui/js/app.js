/* LifeNotes 3.1 · 木星书房 — application shell, library, dialogs and workflows */
(function () {
  'use strict';
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const FOLDER_TONES = ['#b47743', '#b45b3b', '#9b7a4e', '#7f7b5b', '#b06f51', '#b78a56', '#9b6c56', '#a88461'];
  const COLORS = ['#2f2118', '#b25832', '#a64536', '#3c6c80', '#55715b', '#8a5a2b', '#7c4a58', '#9b6f42', '#715b45', '#c48a48', '#d39a58', '#fff7e8'];
  const BLOCK_LABELS = { p: '正文', div: '正文', h1: '标题 1', h2: '标题 2', h3: '小标题', h4: '小标题', blockquote: '引用' };
  function normalizeColorHex(value) {
    const v = String(value || '').trim().toLowerCase();
    if (/^#[0-9a-f]{6}$/.test(v)) return v;
    if (/^#[0-9a-f]{3}$/.test(v)) return '#' + v.slice(1).split('').map((c) => c + c).join('');
    const m = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/.exec(v);
    if (m) return '#' + [m[1], m[2], m[3]].map((n) => Math.max(0, Math.min(255, Number(n))).toString(16).padStart(2, '0')).join('');
    return '#2f2118';
  }

  const ICONS = {
    home: '<path d="M3 10.5L12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9.5 21v-6.5h5V21"/>',
    files: '<path d="M4 19.5V5a2 2 0 012-2h12v18H6a2 2 0 01-2-2z"/><path d="M8 7h6M8 11h6"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M16.5 16.5L21 21"/>',
    export: '<path d="M12 15V3"/><path d="M7 8l5-5 5 5"/><path d="M4 15v4a2 2 0 002 2h12a2 2 0 002-2v-4"/>',
    keyboard: '<rect x="2" y="5" width="20" height="14" rx="2.5"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M7 13h.01M11 13h.01M15 13h2M7 16h10"/>',
    settings: '<path d="M4 6h9M18 6h2M4 12h2M10 12h10M4 18h6M15 18h5"/><circle cx="15.5" cy="6" r="2.2"/><circle cx="8" cy="12" r="2.2"/><circle cx="12.5" cy="18" r="2.2"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
    chevronRight: '<path d="M9 5l7 7-7 7"/>',
    chevronLeft: '<path d="M15 5l-7 7 7 7"/>',
    chevronDown: '<path d="M6 9l6 6 6-6"/>',
    arrowLeft: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    arrowUpRight: '<path d="M7 17L17 7M9 7h8v8"/>',
    folder: '<path d="M3 7a2 2 0 012-2h5l2 2h7a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>',
    folderPlus: '<path d="M3 7a2 2 0 012-2h5l2 2h7a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"/><path d="M12 11v6M9 14h6"/>',
    folderOpen: '<path d="M3 7a2 2 0 012-2h5l2 2h7a2 2 0 012 2v1H3z"/><path d="M3 10h18l-2 9H5z"/>',
    fileText: '<path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>',
    note: '<rect x="5" y="3" width="14" height="18" rx="2.5"/><path d="M9 8h6M9 12h6M9 16h4"/>',
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 013 3L8 18l-4 1 1-4z"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/>',
    undo: '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 010 12h-3"/>',
    redo: '<path d="M15 14l5-5-5-5"/><path d="M20 9H10a6 6 0 000 12h3"/>',
    list: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.8" cy="6" r="1" fill="currentColor" stroke="none"/><circle cx="3.8" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="3.8" cy="18" r="1" fill="currentColor" stroke="none"/>',
    listOrdered: '<path d="M12 5h9M12 12h9M12 19h9"/><text x="1.8" y="8.2" font-family="Arial, Helvetica, sans-serif" font-size="8.4" font-weight="700" fill="currentColor" stroke="none">1</text><text x="1.8" y="15.2" font-family="Arial, Helvetica, sans-serif" font-size="8.4" font-weight="700" fill="currentColor" stroke="none">2</text><text x="1.8" y="22.2" font-family="Arial, Helvetica, sans-serif" font-size="8.4" font-weight="700" fill="currentColor" stroke="none">3</text>',
    table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16M15 4v16"/>',
    imageRow: '<rect x="2" y="5" width="20" height="14" rx="2.5"/><path d="M8 5v14M16 5v14"/><path d="M4.5 15l1.8-2.2 1.7 1.8"/>',
    textSet: '<path d="M7 4h10a2 2 0 012 2v14l-7-4-7 4V6a2 2 0 012-2z"/><path d="M9.5 9h5M9.5 12h4"/>',
    image: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9" r="1.4"/><path d="M4 17l5-5 4 3 3-2 4 4"/>',
    imagePlus: '<path d="M21 13V6a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2h8"/><circle cx="8.5" cy="9" r="1.4"/><path d="M3.5 17l5-5 4 3 2-1.4"/><path d="M18 15v6M15 18h6"/>',
    eraser: '<path d="M4.5 15.5l9.5-9.5a2 2 0 012.8 0l1.2 1.2a2 2 0 010 2.8L10 18H6l-2.5-2.5z"/><path d="M9 18h11M10 10l4 4"/>',
    check: '<path d="M4.5 12.5l5 5L20 6.5"/>',
    minus: '<path d="M5 12h14"/>',
    zoomIn: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M10.5 7.5v6M7.5 10.5h6"/>',
    zoomOut: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M7.5 10.5h6"/>',
    zoom: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M10.5 8v5M8 10.5h5"/>',
    eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    caption: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M8 10h8M8 14h5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
    rotateLeft: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    rotateRight: '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
    layerUp: '<path d="M12 19V6M6.5 11.5L12 6l5.5 5.5"/>',
    layerDown: '<path d="M12 5v13M6.5 12.5L12 18l5.5-5.5"/>',
    rowUp: '<rect x="3" y="11" width="18" height="9" rx="2"/><path d="M12 8V2M9 5l3-3 3 3"/>',
    rowDown: '<rect x="3" y="4" width="18" height="9" rx="2"/><path d="M12 16v6M9 19l3 3 3-3"/>',
    colLeft: '<rect x="11" y="3" width="10" height="18" rx="2"/><path d="M7 12H1M4 9l-3 3 3 3"/>',
    colRight: '<rect x="3" y="3" width="10" height="18" rx="2"/><path d="M17 12h6M20 9l3 3-3 3"/>',
    external: '<path d="M14 4h6v6M20 4L10 14"/><path d="M20 14v5a2 2 0 01-2 2H5a2 2 0 01-2-2V6a2 2 0 012-2h5"/>',
    unlink: '<path d="M10 13a5 5 0 007 0l2-2a5 5 0 00-7-7l-1 1"/><path d="M14 11a5 5 0 00-7 0l-2 2a5 5 0 007 7l1-1"/><path d="M4 4l16 16"/>',
    scissors: '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.1 8.1L20 20M8.1 15.9L20 4"/>',
    copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2"/>',
    clipboard: '<rect x="5" y="5" width="14" height="17" rx="2"/><path d="M9 5V3h6v2M9 11h6M9 15h4"/>',
    selectAll: '<rect x="3" y="3" width="18" height="18" rx="2" stroke-dasharray="3 3"/><path d="M8 12l3 3 5-6"/>',
    database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
    monitor: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5 4.5-5"/>',
    refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.2 8a7 7 0 0111.5-1.2L20 12M4 12l2.3 5.2A7 7 0 0017.8 16"/>',
    download: '<path d="M12 3v12M7 10l5 5 5-5M4 20h16"/>',
    upload: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>',
    sparkles: '<path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
    palette: '<path d="M12 3a9 9 0 000 18h1.4a2 2 0 001.6-3.2 1.6 1.6 0 011.2-2.6H18a3.5 3.5 0 003.5-3.5C21.2 6.6 17.1 3 12 3z"/><circle cx="7.5" cy="11" r="1" fill="currentColor" stroke="none"/><circle cx="10" cy="7.5" r="1" fill="currentColor" stroke="none"/><circle cx="14.5" cy="7.5" r="1" fill="currentColor" stroke="none"/>',
    moon: '<path d="M20 15.2A8.5 8.5 0 018.8 4 8.5 8.5 0 1020 15.2z"/>',
    more: '<circle cx="5" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.2" fill="currentColor" stroke="none"/>',
  };
  function icon(name, size) {
    const path = ICONS[name] || ICONS.note;
    return `<span class="svg-icon"${size ? ` style="font-size:${size}px"` : ''}><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${path}</svg></span>`;
  }
  function hydrateIcons(root = document) {
    $$('[data-icon]', root).forEach((el) => { el.innerHTML = icon(el.dataset.icon).replace(/^<span[^>]*>|<\/span>$/g, ''); el.removeAttribute('data-icon'); });
  }

  const state = {
    appVersion: '3.1.1', dataDir: '', configDir: '', stats: {}, folders: [], notes: [],
    config: { zoom: 1, page_width: 960, fit_width: false, open_tabs: [], active_note_id: null, restore_tabs: true },
    openTabs: [], activeNoteId: null, activeView: 'home', libraryFolder: null,
    note: null, rows: new Map(), sets: new Map(),
    dirty: false, saving: false, savingInternally: false, saveTimer: null, savedAt: null, saveError: false,
    searchDraft: '', searchResults: null, searchPending: false, searchTimer: null, searchSeq: 0,
    expandedFolders: new Set(), settingsTab: 'general', modal: null, lightboxOpen: false, findOpen: false,
    batchRunning: false, batchCancel: false, uiSaveTimer: null, dragInfo: null,
    untouchedNew: new Set(),
  };
  const app = { state };
  window.LN = app;

  async function api(cmd, body) {
    const res = await fetch('/api/' + cmd, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    if (!res.ok) throw new Error('本地服务返回错误（' + res.status + '）');
    let data;
    try { data = await res.json(); } catch (e) { throw new Error('本地服务响应异常'); }
    if (!data || data.ok !== true) throw new Error((data && data.error) || '操作失败');
    return data;
  }
  app.api = api;

  /* ------------------------------- Small UI ------------------------------- */
  function toast(message, type = 'success', duration = 2800) {
    const host = $('#toastHost');
    const el = document.createElement('div');
    el.className = 'toast' + (type === 'error' ? ' is-error' : '');
    el.innerHTML = icon(type === 'error' ? 'info' : type === 'info' ? 'sparkles' : 'check') + `<span>${esc(message)}</span>`;
    host.appendChild(el);
    if (duration > 0) setTimeout(() => { el.classList.add('is-leaving'); setTimeout(() => el.remove(), 260); }, duration);
    return el;
  }
  app.toast = toast;
  function dismissToast(el) { if (!el || !el.isConnected) return; el.classList.add('is-leaving'); setTimeout(() => el.remove(), 260); }

  function closeContextMenu() { const r = $('#contextRoot'); if (r) r.innerHTML = ''; }
  function closePopover() { const r = $('#popoverRoot'); if (r) r.innerHTML = ''; }
  app.openContextMenu = function (x, y, items) {
    closeContextMenu(); closePopover();
    const root = $('#contextRoot');
    const menu = document.createElement('div'); menu.className = 'context-menu'; menu.setAttribute('role', 'menu');
    for (const it of items) {
      if (it.sep) { const s = document.createElement('div'); s.className = 'menu-sep'; menu.appendChild(s); continue; }
      if (it.label && it.header) { const h = document.createElement('div'); h.className = 'menu-label'; h.textContent = it.label; menu.appendChild(h); continue; }
      const btn = document.createElement('button'); btn.type = 'button'; btn.className = 'menu-item' + (it.danger ? ' is-danger' : ''); btn.disabled = !!it.disabled;
      btn.innerHTML = (it.icon ? icon(it.icon) : '<span class="svg-icon"></span>') + `<span>${esc(it.label)}</span>` + (it.shortcut ? `<span class="menu-shortcut">${esc(it.shortcut)}</span>` : '');
      btn.addEventListener('click', () => { closeContextMenu(); if (it.action) it.action(); });
      menu.appendChild(btn);
    }
    root.appendChild(menu);
    const r = menu.getBoundingClientRect();
    menu.style.left = Math.max(8, Math.min(window.innerWidth - r.width - 8, x)) + 'px';
    menu.style.top = Math.max(8, Math.min(window.innerHeight - r.height - 8, y)) + 'px';
  };

  function openPopover(anchor, html, onMount, width) {
    closePopover(); closeContextMenu();
    const root = $('#popoverRoot'); const pop = document.createElement('div'); pop.className = 'popover'; pop.innerHTML = html;
    if (width) pop.style.width = width + 'px';
    root.appendChild(pop);
    if (onMount) onMount(pop);
    const a = anchor.getBoundingClientRect(), r = pop.getBoundingClientRect();
    let left = a.left + a.width / 2 - r.width / 2;
    left = Math.max(8, Math.min(window.innerWidth - r.width - 8, left));
    let top = a.bottom + 7;
    if (top + r.height > window.innerHeight - 8) top = Math.max(8, a.top - r.height - 7);
    pop.style.left = left + 'px'; pop.style.top = top + 'px';
    return pop;
  }

  function formatCardDate(str) {
    if (!str) return '';
    const d = new Date(String(str).replace(' ', 'T')); if (isNaN(d.getTime())) return String(str).slice(0, 10);
    const now = new Date(); const day = (x) => `${x.getFullYear()}-${x.getMonth()}-${x.getDate()}`;
    const pad = (n) => String(n).padStart(2, '0'); const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    if (day(d) === day(now)) return `今天 ${hm}`;
    const yest = new Date(now.getTime() - 86400000); if (day(d) === day(yest)) return `昨天 ${hm}`;
    if (d.getFullYear() === now.getFullYear()) return `${d.getMonth() + 1}月${d.getDate()}日`;
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }
  function formatFullDate(str) { return String(str || '').replace('T', ' ').slice(0, 16) || '刚刚'; }
  function formatRecordDate(str) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(str || '')); if (!m) return String(str || '').slice(0, 10);
    const y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]); const now = new Date();
    if (y === now.getFullYear()) return `${mo}月${d}日`;
    return `${y}年${mo}月${d}日`;
  }
  function highlight(text, query) {
    const safe = esc(text || ''); const q = String(query || '').trim(); if (!q) return safe;
    const escaped = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    try { return safe.replace(new RegExp(`(${escaped})`, 'ig'), '<mark>$1</mark>'); } catch (e) { return safe; }
  }
  function folderPathNames(id) {
    const map = new Map(state.folders.map((f) => [f.id, f])); const names = []; const seen = new Set(); let cur = id;
    while (cur != null && !seen.has(cur)) { seen.add(cur); const f = map.get(cur); if (!f) break; names.unshift(f.name); cur = f.parent_id; }
    return names;
  }
  function folderPathText(id) { const n = folderPathNames(id); return n.length ? n.join(' / ') : '我的文件'; }
  function descendantIds(folderId) {
    const out = new Set([folderId]); let grew = true;
    while (grew) { grew = false; for (const f of state.folders) if (f.parent_id != null && out.has(f.parent_id) && !out.has(f.id)) { out.add(f.id); grew = true; } }
    return out;
  }
  function expandAncestors(folderId) { const map = new Map(state.folders.map((f) => [f.id, f])); let cur = folderId; while (cur != null) { state.expandedFolders.add(cur); const f = map.get(cur); cur = f ? f.parent_id : null; } }
  function noteMeta(id) { return state.notes.find((n) => n.id === id); }
  function setNoteMetaTitle(id, title, updated) { const m = noteMeta(id); if (m) { m.title = title; if (updated) m.updated_at = updated; } }
  function showView(view) {
    if (view === 'editor') state.activeView = 'editor';
    $('#libraryView').classList.toggle('is-hidden', view === 'editor');
    $('#editorView').classList.toggle('is-hidden', view !== 'editor');
  }

  /* The old left rail is gone; top-bar actions and editor tools replaced it. */
  function renderRail() { /* kept as a no-op for call sites that refresh chrome */ }

  /* ---------------------------------- Tabs --------------------------------- */
  function tabSaveClass(id) {
    if (state.untouchedNew.has(id)) return 'is-unsaved';
    if (state.activeView === 'editor' && state.activeNoteId === id) {
      if (state.saving) return 'is-saving';
      if (state.dirty) return 'is-dirty';
    }
    return 'is-saved';
  }
  function tabSaveLabel(cls) {
    return cls === 'is-saving' ? '保存中' : cls === 'is-unsaved' ? '新建未保存' : cls === 'is-dirty' ? '有修改待保存' : '已保存';
  }
  function renderTabs() {
    const host = $('#tabbar'); const homeActive = state.activeView !== 'editor';
    let html = `<div class="tabs-scroll"><div class="tab tab-home ${homeActive ? 'is-active' : ''}" data-home-tab role="button" tabindex="0">${icon('home', 16)}<span class="tab-label">我的文件</span></div>`;
    for (const id of state.openTabs) {
      const meta = noteMeta(id); if (!meta) continue;
      const active = state.activeView === 'editor' && state.activeNoteId === id;
      const saveCls = tabSaveClass(id);
      html += `<div class="tab ${active ? 'is-active' : ''}" data-note-tab="${id}" role="button" tabindex="0"><span class="tab-icon">${icon('fileText')}</span><span class="tab-label">${esc(meta.title || '未命名笔记')}</span><span class="tab-save-dot ${saveCls}" role="img" aria-label="${tabSaveLabel(saveCls)}"></span><button class="tab-close" data-close-tab="${id}" aria-label="关闭标签">${icon('close')}</button></div>`;
    }
    html += `</div><button class="new-tab-btn" data-top-action="new-tab" aria-label="新建笔记" title="新建笔记">${icon('plus')}</button><button class="new-tab-btn" data-top-action="shortcuts" aria-label="快捷键" title="快捷键">${icon('keyboard')}</button><button class="new-tab-btn" data-top-action="settings" aria-label="设置" title="设置">${icon('settings')}</button>`;
    host.innerHTML = html;
    requestAnimationFrame(() => {
      const active = host.querySelector('.tab.is-active');
      if (active) active.scrollIntoView({ inline: 'nearest', block: 'nearest' });
    });
  }
  function updateTabSaveDot() {
    if (!state.activeNoteId) return;
    const dot = $(`#tabbar [data-note-tab="${state.activeNoteId}"] .tab-save-dot`); if (!dot) return;
    const cls = tabSaveClass(state.activeNoteId);
    dot.classList.remove('is-saved', 'is-dirty', 'is-saving', 'is-unsaved');
    dot.classList.add(cls); dot.setAttribute('aria-label', tabSaveLabel(cls));
  }
  function handleTopAction(action) {
    if (action === 'new-tab') newNote();
    else if (action === 'shortcuts') openShortcutsModal();
    else if (action === 'settings') openSettingsModal();
  }
  function updateTabTitle(id, title) {
    const tab = $(`#tabbar [data-note-tab="${id}"] .tab-label`); if (tab) tab.textContent = title || '未命名笔记';
  }
  function selectTabByIndex(index) {
    const order = ['home', ...state.openTabs]; const target = order[index]; if (target === undefined) return;
    if (target === 'home') showHome(); else openNote(target);
  }
  function cycleTab(delta) {
    const order = ['home', ...state.openTabs]; const cur = state.activeView === 'editor' ? state.activeNoteId : 'home';
    let i = order.indexOf(cur); if (i < 0) i = 0; const next = (i + delta + order.length) % order.length;
    if (order[next] === 'home') showHome(); else openNote(order[next]);
  }
  function askNewNoteSave(noteId) {
    const meta = noteMeta(noteId);
    return new Promise((resolve) => {
      let done = false;
      showModal({
        icon: 'fileText', title: '保存新建的笔记？', kicker: '新建文件', size: 'is-small',
        subtitle: `「${(meta && meta.title) || '未命名笔记'}」刚刚新建，还没有编辑内容。关闭前要保存它吗？`,
        body: '',
        footer: `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-new-note-cancel>取消</button><button class="btn btn-soft" type="button" data-new-note-discard>不保存</button><button class="btn btn-primary" type="button" data-new-note-save>保存</button>`,
        onCancel: () => { if (!done) { done = true; resolve('cancel'); } },
        onMount: (panel) => {
          panel.querySelector('[data-new-note-cancel]').addEventListener('click', () => { if (done) return; done = true; resolveModal(); resolve('cancel'); });
          panel.querySelector('[data-new-note-discard]').addEventListener('click', () => { if (done) return; done = true; resolveModal(); resolve('discard'); });
          panel.querySelector('[data-new-note-save]').addEventListener('click', () => { if (done) return; done = true; resolveModal(); resolve('save'); });
          setTimeout(() => { const b = panel.querySelector('[data-new-note-save]'); if (b) b.focus(); }, 20);
        }
      });
    });
  }
  async function discardUntouchedNote(id) {
    try { await api('delete_note', { id }); }
    catch (e) { toast(e.message || '无法清理新建的空白文件', 'error'); return false; }
    state.untouchedNew.delete(id);
    state.openTabs = state.openTabs.filter((t) => t !== id);
    if (state.note && state.note.id === id) {
      clearTimeout(state.saveTimer); state.saveTimer = null;
      state.note = null; state.activeNoteId = null; state.dirty = false; state.savedAt = null;
    }
    return true;
  }
  async function closeTab(id) {
    if (!state.openTabs.includes(id)) return;
    const idx = state.openTabs.indexOf(id); const wasActive = state.activeView === 'editor' && state.activeNoteId === id;
    if (state.untouchedNew.has(id)) {
      const choice = await askNewNoteSave(id);
      if (choice === 'cancel') return;
      if (choice === 'discard') {
        if (!(await discardUntouchedNote(id))) return;
        if (LNEditor.activeRowId) LNEditor.exitRowEdit();
        await refreshData();
        const next = state.openTabs[idx] ?? state.openTabs[idx - 1] ?? null;
        if (wasActive) {
          LNEditor.closeFind(); saveUiStateNow();
          if (next != null) await openNote(next); else await showHome();
        } else {
          saveUiStateNow(); if (state.activeView !== 'editor') renderLibrary(); renderTabs();
        }
        toast('已丢弃新建的空白笔记', 'success', 1800);
        return;
      }
      state.untouchedNew.delete(id);
    }
    if (wasActive) { if (LNEditor.activeRowId) LNEditor.exitRowEdit(); await saveNow(); LNEditor.closeFind(); }
    state.openTabs = state.openTabs.filter((t) => t !== id);
    if (wasActive) {
      state.activeNoteId = null; state.note = null; state.dirty = false; state.savedAt = null;
      const next = state.openTabs[idx] ?? state.openTabs[idx - 1] ?? null;
      saveUiStateNow();
      if (next != null) await openNote(next); else showHome();
    } else { saveUiStateNow(); renderTabs(); }
  }
  async function closeOtherTabs(id) {
    for (const t of state.openTabs.filter((x) => x !== id)) {
      if (!state.untouchedNew.has(t)) continue;
      const choice = await askNewNoteSave(t);
      if (choice === 'cancel') return;
      if (choice === 'discard') { if (!(await discardUntouchedNote(t))) return; }
      else state.untouchedNew.delete(t);
    }
    const wasActiveOther = state.activeView === 'editor' && state.activeNoteId !== id;
    if (wasActiveOther && state.note) { if (LNEditor.activeRowId) LNEditor.exitRowEdit(); await saveNow(); LNEditor.closeFind(); }
    state.openTabs = state.openTabs.filter((t) => t === id);
    saveUiStateNow();
    if (wasActiveOther) {
      state.activeNoteId = null; state.note = null; state.dirty = false;
      await refreshData(); await openNote(id);
    } else {
      await refreshData();
      if (state.activeView !== 'editor') renderLibrary();
      renderTabs();
    }
  }

  /* ------------------------------ Saving state ----------------------------- */
  function scheduleSave(delay = 850) {
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(() => { state.saveTimer = null; saveNow(); }, delay);
  }
  function currentWordCount() {
    if (!LNEditor.rich) return 0;
    return LNEditor.rich.innerText.replace(/\u200b/g, '').replace(/\s+/g, '').length;
  }
  function renderSaveState() {
    updateTabSaveDot();
  }
  function onContentChanged(kind) {
    if (!state.note) return;
    state.untouchedNew.delete(state.note.id);
    state.dirty = true; state.saveError = false;
    scheduleSave(kind === 'row-live' ? 650 : 850);
    renderSaveState(); updatePaperMeta();
  }
  app.onContentChanged = onContentChanged;
  function onTitleChanged(value) {
    if (!state.note) return;
    state.untouchedNew.delete(state.note.id);
    state.note.title = value.trim() || '未命名笔记';
    state.dirty = true; state.saveError = false; scheduleSave(); renderSaveState(); updatePaperMeta();
    setNoteMetaTitle(state.note.id, value.trim() || '未命名笔记');
    updateTabTitle(state.note.id, value.trim() || '未命名笔记');
  }
  app.onTitleChanged = onTitleChanged;
  async function saveNow(opts = {}) {
    if (!state.note) return true;
    if (opts.force) state.untouchedNew.delete(state.note.id);
    clearTimeout(state.saveTimer); state.saveTimer = null;
    if (!state.dirty && !opts.force) return true;
    if (state.saving) { await state.saving; if (state.dirty) return saveNow(opts); return true; }
    const noteId = state.note.id; const title = (LNEditor.titleInput.value || '').trim() || '未命名笔记';
    const html = LNEditor.serialize(); const text = LNEditor.rich.innerText.replace(/\u200b/g, '').replace(/\n{3,}/g, '\n\n').trim();
    state.saving = true; state.dirty = false; state.saveError = false; renderSaveState();
    const promise = (async () => {
      try {
        const res = await api('save_note', { id: noteId, title, html, text });
        if (state.note && state.note.id === noteId) {
          state.note.updated_at = res.updated_at; state.note.title = title; state.note.content_html = html; state.note.content_text = text;
          state.savedAt = res.updated_at; state.saveError = false;
          const m = noteMeta(noteId); if (m) { m.title = title; m.updated_at = res.updated_at; m.content_html = undefined; m.content_text = undefined; m.text_len = text.replace(/\s+/g, '').length; m.snippet = text.replace(/\s+/g, ' ').slice(0, 180); }
          setNoteMetaTitle(noteId, title, res.updated_at); updateTabTitle(noteId, title); updatePaperMeta();
        }
        if (state.dirty) scheduleSave(350);
        return true;
      } catch (e) {
        state.dirty = true; state.saveError = true; toast(e.message || '保存失败', 'error');
        return false;
      } finally {
        state.saving = false; renderSaveState(); updatePaperMeta();
      }
    })();
    state.saving = promise; const ok = await promise;
    if (state.saving === promise) state.saving = false;
    return ok;
  }
  app.saveNow = saveNow;
  function saveUiStateNow() {
    clearTimeout(state.uiSaveTimer); state.uiSaveTimer = null;
    state.config.open_tabs = state.openTabs.slice(); state.config.active_note_id = state.activeView === 'editor' ? state.activeNoteId : null;
    const payload = { zoom: state.config.zoom, page_width: state.config.page_width, fit_width: state.config.fit_width, restore_tabs: state.config.restore_tabs, open_tabs: state.openTabs.slice(), active_note_id: state.config.active_note_id };
    return api('save_ui', payload).catch(() => {});
  }
  function saveUiState() {
    if (state.uiSaveTimer) return;
    state.uiSaveTimer = setTimeout(() => { state.uiSaveTimer = null; saveUiStateNow(); }, 120);
  }
  function renderEditorToolbar() {
    if (state.activeView !== 'editor' || !state.note) return;
    const tb = $('#editorToolbar'); if (!tb) return; const s = LNEditor.getToolbarState();
    if (s.rowEditing) {
      tb.innerHTML = `
        <span class="row-edit-label">${icon('imageRow')}图片行</span><span class="tb-sep"></span>
        <button class="tb tb-wide" data-action="row-add" aria-label="添加图片">${icon('imagePlus')}<span>添加图片</span></button>
        <span class="tb-sep"></span>
        <button class="tb" data-action="row-rotate-left" ${s.hasSelection ? '' : 'disabled'} aria-label="逆时针旋转 90 度">${icon('rotateLeft')}</button>
        <button class="tb" data-action="row-rotate-right" ${s.hasSelection ? '' : 'disabled'} aria-label="顺时针旋转 90 度">${icon('rotateRight')}</button>
        <button class="tb" data-action="row-layer-up" ${s.canUp ? '' : 'disabled'} aria-label="上移一层">${icon('layerUp')}</button>
        <button class="tb" data-action="row-layer-down" ${s.canDown ? '' : 'disabled'} aria-label="下移一层">${icon('layerDown')}</button>
        <span class="tb-sep"></span>
        <button class="tb" data-action="row-undo" ${s.undo ? '' : 'disabled'} aria-label="撤销画布操作">${icon('undo')}</button>
        <button class="tb" data-action="row-redo" ${s.redo ? '' : 'disabled'} aria-label="重做画布操作">${icon('redo')}</button>
        <button class="tb" data-action="row-delete" ${s.canDelete ? '' : 'disabled'} aria-label="删除所选图片">${icon('trash')}</button>
        <span class="tb-spacer"></span>
        <span class="tb-label">${icon('info')}<span>右键图片可编辑说明或图层</span></span>
        <button class="tb tb-wide row-done-btn" data-action="row-done">${icon('check')}<span>完成</span></button>`;
      return;
    }
    const block = BLOCK_LABELS[s.block] || '正文';
    const colorVal = s.color || '#2f2118';
    const colorHex = (() => { const d = document.createElement('span'); d.style.color = colorVal; document.body.appendChild(d); const c = getComputedStyle(d).color; d.remove(); const m = /rgba?\((\d+),\s*(\d+),\s*(\d+)/.exec(c); return m ? '#' + [m[1], m[2], m[3]].map((x) => Number(x).toString(16).padStart(2, '0')).join('') : '#2f2118'; })();
    tb.innerHTML = `
      <button class="tb" data-action="undo" ${s.undo ? '' : 'disabled'} aria-label="撤销">${icon('undo')}</button>
      <button class="tb" data-action="redo" ${s.redo ? '' : 'disabled'} aria-label="重做">${icon('redo')}</button>
      <span class="tb-sep"></span>
      <button class="tb tb-wide" data-action="block" aria-label="段落样式"><span>${esc(block)}</span>${icon('chevronDown')}</button>
      <button class="tb ${s.bold ? 'is-active' : ''}" data-action="bold" aria-label="粗体"><span class="tb-text">B</span></button>
      <button class="tb ${s.italic ? 'is-active' : ''}" data-action="italic" aria-label="斜体"><span class="tb-italic">I</span></button>
      <button class="tb ${s.underline ? 'is-active' : ''}" data-action="underline" aria-label="下划线"><span class="tb-underline">U</span></button>
      <button class="tb ${s.strike ? 'is-active' : ''}" data-action="strike" aria-label="删除线"><span class="tb-strike">S</span></button>
      <button class="tb tb-color" data-action="color" aria-label="文字颜色"><span class="color-a" style="color:${colorHex}">A</span><span class="color-bar" style="background:${colorHex}"></span></button>
      <span class="tb-sep"></span>
      <button class="tb ${s.ul ? 'is-active' : ''}" data-action="ul" aria-label="无序列表">${icon('list')}</button>
      <button class="tb ${s.ol ? 'is-active' : ''}" data-action="ol" aria-label="有序列表"><span class="ol-icon" aria-hidden="true"><span>1</span><i></i><span>2</span><i></i><span>3</span><i></i></span></button>
      <span class="tb-sep"></span>
      <button class="tb" data-action="table" aria-label="插入表格">${icon('table')}</button>
      <button class="tb tb-wide" data-action="row" aria-label="插入图片行">${icon('imageRow')}<span>图片行</span></button>
      <button class="tb tb-wide" data-action="textset" aria-label="插入文字集">${icon('textSet')}<span>文字集</span></button>
      <button class="tb" data-action="inline-image" aria-label="插入单张图片" title="插入单张图片">${icon('image')}</button>
      <button class="tb" data-action="find-in-note" aria-label="搜索本文" title="搜索本文">${icon('search')}</button>
      <button class="tb" data-action="export-current" aria-label="导出当前文档" title="导出当前文档">${icon('export')}</button>
      <div class="zoom-group"><button class="tb" data-action="zoom-out" aria-label="缩小">${icon('minus')}</button><button class="zoom-value" data-action="zoom-reset">${Math.round(state.config.zoom * 100)}%</button><button class="tb" data-action="zoom-in" aria-label="放大">${icon('plus')}</button></div>`;
  }
  app.renderEditorToolbar = renderEditorToolbar;

  function updatePaperMeta() {
    if (!state.note) return;
    const crumb = $('#paperCrumb'), meta = $('#paperMeta'); if (!crumb || !meta) return;
    const path = folderPathNames(state.note.group_id);
    const crumbHtml = [icon('folder'), `<span>我的文件</span>`].concat(path.flatMap((n) => ['<span class="crumb-dot"></span>', `<span>${esc(n)}</span>`])).join('');
    crumb.innerHTML = crumbHtml;
    const ts = state.saving ? '保存中…' : state.dirty ? '编辑中' : state.saveError ? '保存失败' : (state.note.updated_at ? '更新于 ' + formatFullDate(state.note.updated_at) : '');
    meta.innerHTML = `<span>${esc(ts)}</span><span class="meta-dot"></span><span>${currentWordCount()} 字</span><span class="meta-dot"></span><span>自动保存已开启</span>`;
    const title = LNEditor.titleInput ? LNEditor.titleInput.value : state.note.title;
    document.title = `${title || '无标题笔记'} · LifeNotes`;
  }
  app.updatePaperMeta = updatePaperMeta;

  /* ------------------------------- Library UI ------------------------------ */
  function folderCard(f, idx) {
    const tone = FOLDER_TONES[idx % FOLDER_TONES.length];
    const totalNotes = f.total_notes ?? f.note_count ?? 0, totalFolders = f.total_folders ?? f.folder_count ?? 0;
    const meta = [];
    if (totalNotes) meta.push(`<b>${totalNotes}</b> 篇文档`);
    if (totalFolders) meta.push(`<b>${totalFolders}</b> 个子文件夹`);
    if (!meta.length) meta.push('空文件夹');
    return `<article class="folder-card" data-folder-card="${f.id}" draggable="true" style="--tone:${tone}" tabindex="0">
      <div class="folder-top"><span class="folder-icon">${icon('folder')}</span><span class="folder-go">${icon('arrowUpRight')}</span></div>
      <h3 class="folder-name">${esc(f.name)}</h3>
      <p class="folder-meta">${meta.join('<span class="dot-sep"></span>')}</p>
    </article>`;
  }
  function noteCard(note, opts = {}) {
    const title = note.title || '未命名笔记'; const snippet = note.snippet || ''; const q = opts.highlight || '';
    const chars = note.text_len != null ? note.text_len : snippet.length;
    const live = noteMeta(note.id); const recs = note.edit_records || (live && live.edit_records) || [];
    const rec = recs[0] || null;
    const shownDate = rec ? formatRecordDate(rec.edited_at) : formatCardDate(note.updated_at);
    const recMark = rec ? (recs.length > 1 ? `<span class="record-mark record-count" title="已记录 ${recs.length} 条编辑时间">${recs.length}</span>` : (rec.description ? '<span class="record-mark">记</span>' : '')) : '';
    return `<article class="note-card" data-note-card="${note.id}" draggable="true" tabindex="0">
      <div class="note-card-top"><span class="note-mark">${icon('fileText')}</span><span class="note-date ${rec ? 'is-recorded' : ''}">${rec ? icon('clock') : ''}<span>${esc(shownDate)}</span>${recMark}</span></div>
      <h3>${q ? highlight(title, q) : esc(title)}</h3>
      <p class="note-snippet">${q ? highlight(snippet, q) : esc(snippet)}</p>
      <div class="note-card-foot"><span class="note-folder">${icon('folder')}<span>${esc(note.folder_path || '我的文件')}</span></span><span class="note-chars">${chars} 字</span></div>
    </article>`;
  }
  function emptyState(title, text, actionHtml = '') {
    return `<div class="empty-state"><div class="empty-planet"><img src="/assets/logo.svg" alt=""></div><h3>${esc(title)}</h3><p>${esc(text)}</p>${actionHtml}</div>`;
  }
  function treeHtml() {
    const kids = new Map(); for (const f of state.folders) { const k = f.parent_id == null ? 0 : f.parent_id; if (!kids.has(k)) kids.set(k, []); kids.get(k).push(f); }
    for (const arr of kids.values()) arr.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || a.id - b.id);
    let html = `<div class="tree-nav">`;
    const rootActive = state.libraryFolder == null;
    html += `<button class="tree-row tree-root-row ${rootActive ? 'is-active' : ''}" data-tree-folder="root" style="--depth:0"><span class="tree-toggle is-empty">${icon('chevronRight')}</span><span class="tree-folder-icon">${icon('home')}</span><span class="tree-label">我的文件</span><span class="tree-n">${state.notes.length}</span></button>`;
    const walk = (parentId, depth) => {
      for (const f of (kids.get(parentId) || [])) {
        const hasKids = kids.has(f.id) && kids.get(f.id).length > 0; const open = state.expandedFolders.has(f.id);
        const active = state.libraryFolder === f.id;
        html += `<button class="tree-row ${active ? 'is-active' : ''}" data-tree-folder="${f.id}" draggable="true" style="--depth:${depth}"><span class="tree-toggle ${hasKids ? '' : 'is-empty'} ${open ? 'is-open' : ''}" data-tree-toggle="${f.id}">${icon('chevronRight')}</span><span class="tree-folder-icon">${icon(open && hasKids ? 'folderOpen' : 'folder')}</span><span class="tree-label">${esc(f.name)}</span><span class="tree-n">${f.total_notes ?? f.note_count ?? 0}</span></button>`;
        if (hasKids && open) walk(f.id, depth + 1);
      }
    };
    walk(0, 1);
    html += `</div>`;
    return html;
  }
  function librarySearchHtml(placeholder) {
    return `<label class="global-search">${icon('search')}<input id="globalSearchInput" type="text" value="${esc(state.searchDraft)}" placeholder="${esc(placeholder)}" autocomplete="off" spellcheck="false" aria-label="搜索笔记">${state.searchDraft ? `<button type="button" class="search-clear" data-action="clear-search" aria-label="清空搜索">${icon('close')}</button>` : ''}<span class="kbd-hint">Ctrl K</span></label>`;
  }
  function renderLibrary() {
    const root = $('#libraryView');
    const activeFolder = state.libraryFolder != null ? state.folders.find((f) => f.id === state.libraryFolder) : null;
    const inFolder = state.activeView === 'folder' && activeFolder;
    let crumbs = '';
    if (inFolder) {
      const names = []; let cur = activeFolder; const map = new Map(state.folders.map((f) => [f.id, f])); while (cur) { names.unshift(cur); cur = cur.parent_id != null ? map.get(cur.parent_id) : null; }
      const parts = [`<button class="crumb-btn" data-action="open-home">我的文件</button>`];
      names.forEach((f, i) => { parts.push('<span class="crumb-sep">/</span>'); if (i === names.length - 1) parts.push(`<span class="crumb-current">${esc(f.name)}</span>`); else parts.push(`<button class="crumb-btn" data-crumb-folder="${f.id}">${esc(f.name)}</button>`); });
      crumbs = parts.join('');
    }
    root.innerHTML = `
      <aside class="tree-panel">
        <div class="tree-head"><div class="tree-eyebrow">LIBRARY</div><div class="tree-title-row"><h2 class="tree-title">书房目录</h2><button class="tree-add" data-action="new-root-folder" aria-label="新建大文件夹">${icon('plus')}</button></div><div class="tree-count">${state.stats.notes || 0} 篇笔记 · ${state.stats.folders || 0} 个文件夹</div></div>
        ${treeHtml()}
        <div class="tree-tip">${icon('sparkles')}<span>把卡片拖到文件夹上即可整理。<br>右键文档可以重命名、导出或记录编辑时间。</span></div>
      </aside>
      <div class="library-main" id="libraryMain">
        <div class="library-inner">
          <div id="libraryPageHead">${inFolder ? `
            <div class="folder-head">
              <div class="folder-crumb-row"><button class="back-btn" data-action="folder-back" aria-label="返回上一级">${icon('arrowLeft')}</button><div class="crumbs">${crumbs}</div></div>
              <div class="folder-title-row"><div><h1 class="folder-title">${esc(activeFolder.name)}</h1><p class="folder-sub">${activeFolder.note_count || 0} 篇直接文档 · ${activeFolder.folder_count || 0} 个子文件夹</p></div>
                <div class="folder-actions"><button class="btn btn-primary btn-small" data-action="new-note" data-folder-id="${activeFolder.id}">${icon('plus')}新建文档</button><button class="btn btn-soft btn-small" data-action="new-subfolder">${icon('folderPlus')}新建子文件夹</button><button class="btn btn-soft btn-small" data-action="batch-export">${icon('export')}批量导出</button></div></div>
            </div>
            <div class="tool-row" style="margin-bottom:24px">${librarySearchHtml(`在「${activeFolder.name}」及子文件夹中搜索…`)}</div>` : `
            <section class="home-hero">
              <div><div class="eyebrow">LIFENOTES · 木星书房</div><h1 class="hero-title">把日常，写成自己的<em>星图</em>。</h1><p class="hero-sub">共 ${state.stats.notes || 0} 篇笔记 · ${state.stats.folders || 0} 个文件夹 · 所有内容只保存在这台电脑</p></div>
            </section>
            <div class="tool-row">${librarySearchHtml('搜索标题、正文与文字集…')}<button class="btn btn-primary" data-action="new-note">${icon('plus')}新建文档</button><button class="btn btn-soft" data-action="new-root-folder">${icon('folderPlus')}新建文件夹</button><button class="btn btn-soft" data-action="batch-export">${icon('export')}批量导出</button></div>`}
          </div>
          <div id="libraryContent"></div>
        </div>
      </div>`;
    renderLibraryContent();
  }
  function renderLibraryContent() {
    const host = $('#libraryContent'); if (!host) return;
    const q = state.searchDraft.trim();
    if (q) {
      const res = state.searchResults || [];
      const inFolder = state.activeView === 'folder' && state.libraryFolder != null;
      let html = `<div class="search-summary"><div><h2>${state.searchPending ? '正在翻找…' : (res.length ? `找到 ${res.length} 篇相关笔记` : '没有找到相关笔记')}</h2><p>关键词 <span class="search-query-chip">${esc(q)}</span> · ${inFolder ? `范围：${esc(folderPathText(state.libraryFolder))}（含子文件夹）` : '搜索全部标题、正文与文字集'}</p></div><button class="btn btn-soft btn-small" data-action="clear-search">${icon('close')}清除搜索</button></div>`;
      if (res.length) html += `<div class="note-grid">${res.map((r) => noteCard(r, { highlight: q })).join('')}</div>`;
      else if (!state.searchPending) html += emptyState('星图里暂时没有这一段', '换一个更短的关键词，或者到其他文件夹里找找。', `<button class="btn btn-soft btn-small" data-action="clear-search">清除搜索</button>`);
      host.innerHTML = html; return;
    }
    if (state.activeView === 'folder' && state.libraryFolder != null) {
      const folder = state.folders.find((f) => f.id === state.libraryFolder);
      if (!folder) { host.innerHTML = ''; return; }
      const kids = state.folders.filter((f) => f.parent_id === folder.id).sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || a.id - b.id);
      const notes = state.notes.filter((n) => n.group_id === folder.id);
      let html = '';
      if (kids.length) {
        html += `<section class="section-block"><div class="section-head"><div class="section-title-wrap"><h2 class="section-title">子文件夹</h2><span class="section-count">${kids.length} 个</span></div><button class="section-action" data-action="new-subfolder">${icon('plus')}新建子文件夹</button></div><div class="folder-grid">${kids.map((k, i) => folderCard(k, i)).join('')}</div></section>`;
      }
      html += `<section class="section-block"><div class="section-head"><div class="section-title-wrap"><h2 class="section-title">文档</h2><span class="section-count">${notes.length} 篇</span></div><button class="section-action" data-action="new-note" data-folder-id="${folder.id}">${icon('plus')}新建文档</button></div>`;
      if (notes.length) html += `<div class="note-grid">${notes.map((n) => noteCard(n)).join('')}</div>`;
      else html += emptyState('这个文件夹还没有文档', '可以为它写一篇新笔记，或者从别处把文档拖进来。', `<button class="btn btn-primary btn-small" data-action="new-note" data-folder-id="${folder.id}">${icon('plus')}写下第一篇</button>`);
      html += `</section>`;
      host.innerHTML = html; return;
    }
    // home overview
    const roots = state.folders.filter((f) => f.parent_id == null).sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || a.id - b.id);
    const loose = state.notes.filter((n) => n.group_id == null);
    let html = `<section class="section-block"><div class="section-head"><div class="section-title-wrap"><h2 class="section-title">大文件夹</h2><span class="section-count">${roots.length} 个</span></div><button class="section-action" data-action="new-root-folder">${icon('plus')}新建文件夹</button></div>`;
    html += roots.length ? `<div class="folder-grid">${roots.map((f, i) => folderCard(f, i)).join('')}</div>` : emptyState('还没有文件夹', '建立一个大文件夹，把生活分成彼此安放的章节。', `<button class="btn btn-primary btn-small" data-action="new-root-folder">${icon('folderPlus')}新建大文件夹</button>`);
    html += `</section>`;
    if (loose.length) {
      html += `<section class="section-block"><div class="section-head"><div class="section-title-wrap"><h2 class="section-title">未归档文档</h2><span class="section-count">${loose.length} 篇</span></div><button class="section-action" data-action="new-note">${icon('plus')}新建文档</button></div><div class="note-grid">${loose.map((n) => noteCard(n)).join('')}</div></section>`;
    }
    host.innerHTML = html;
  }

  /* --------------------------- Navigation / notes --------------------------- */
  async function flushBeforeLeavingEditor() {
    if (LNEditor.activeRowId) LNEditor.exitRowEdit();
    LNEditor.closeFind();
    if (state.note && state.activeView === 'editor') await saveNow();
  }
  async function showHome() {
    if (state.activeView === 'editor') await flushBeforeLeavingEditor();
    state.activeNoteId = null; state.activeView = 'home'; state.libraryFolder = null; state.searchDraft = ''; state.searchResults = null; state.searchPending = false;
    saveUiStateNow(); showView('library'); renderRail(); renderTabs(); renderLibrary(); // reset editor dirty indicator while hidden
    const main = $('#libraryMain'); if (main) main.scrollTop = 0;
  }
  async function showLibrary(folderId) {
    if (state.activeView === 'editor') await flushBeforeLeavingEditor();
    if (folderId != null && !state.folders.some((f) => f.id === folderId)) folderId = null;
    state.activeNoteId = null; state.libraryFolder = folderId; state.activeView = folderId == null ? 'home' : 'folder'; state.searchDraft = ''; state.searchResults = null; state.searchPending = false;
    if (folderId != null) expandAncestors(folderId);
    saveUiStateNow(); showView('library'); renderRail(); renderTabs(); renderLibrary();
    const main = $('#libraryMain'); if (main) main.scrollTop = 0;
  }
  app.showLibrary = showLibrary;
  async function openNote(id, opts = {}) {
    const existing = noteMeta(id); if (!existing) { toast('这篇笔记已经不存在', 'error'); return; }
    if (state.activeView === 'editor' && state.note && state.note.id !== id) await flushBeforeLeavingEditor();
    const wasSame = state.activeView === 'editor' && state.note && state.note.id === id;
    if (wasSame && !opts.forceReload) return;
    let bundle;
    try { bundle = await api('get_note', { id }); } catch (e) { toast(e.message || '无法打开笔记', 'error'); return; }
    if (!state.openTabs.includes(id)) state.openTabs.push(id);
    state.note = bundle.note; state.activeNoteId = id; state.activeView = 'editor'; state.dirty = false; state.saving = false; state.saveError = false; state.savedAt = bundle.note.updated_at;
    state.searchDraft = ''; state.searchResults = null; state.searchPending = false;
    showView('editor'); LNEditor.load(bundle); renderRail(); renderTabs();
    applyPageWidthVar();
    $('#editorView').style.setProperty('--zoom', state.config.zoom || 1);
    $('#paperScroll').scrollTop = 0;
    saveUiStateNow(); updatePaperMeta(); renderEditorToolbar();
    requestAnimationFrame(() => { LNEditor.fitRowsSoon(); if (opts.newNote) { try { LNEditor.titleInput.focus(); LNEditor.titleInput.select(); } catch (e) {} } });
  }
  app.openNote = openNote;
  async function refreshData() {
    const boot = await api('bootstrap');
    state.folders = boot.folders || []; state.notes = boot.notes || []; state.stats = boot.stats || {}; state.dataDir = boot.data_dir; state.configDir = boot.config_dir; state.appVersion = boot.app_version || state.appVersion;
    for (const f of state.folders) if (f.folder_count > 0) { /* keep tree tidy: expand nodes on first sight unless collapsed intentionally */ if (!state._seenFolders) state.expandedFolders.add(f.id); }
    state._seenFolders = true;
    const valid = new Set(state.notes.map((n) => n.id));
    state.openTabs = state.openTabs.filter((id) => valid.has(id));
    for (const id of Array.from(state.untouchedNew)) if (!valid.has(id)) state.untouchedNew.delete(id);
    if (state.note) {
      const meta = noteMeta(state.note.id);
      if (meta) {
        state.note.group_id = meta.group_id; state.note.folder_path = meta.folder_path; state.note.edit_records = meta.edit_records || [];
        if (!state.dirty) { state.note.updated_at = meta.updated_at; if (state.activeView !== 'editor') state.note.title = meta.title; }
      }
    }
    renderTabs(); renderRail();
  }
  app.refreshData = refreshData;
  async function newNote(folderId) {
    let gid = folderId;
    if (gid === undefined) { gid = state.activeView === 'folder' ? state.libraryFolder : state.activeView === 'editor' && state.note ? state.note.group_id : null; }
    await saveNow(); if (LNEditor.activeRowId) LNEditor.exitRowEdit();
    try {
      const res = await api('create_note', { group_id: gid ?? null, title: '未命名笔记' });
      state.untouchedNew.add(res.id);
      await refreshData(); await openNote(res.id, { newNote: true, forceReload: true });
      toast('新笔记已创建', 'success', 1600);
    } catch (e) { toast(e.message || '新建笔记失败', 'error'); }
  }
  app.newNote = newNote;

  /* ------------------------------ File operations --------------------------- */
  async function moveItem(kind, id, targetFolderId) {
    try {
      if (kind === 'folder') await api('move_folder', { id, parent_id: targetFolderId ?? null });
      else await api('move_note', { id, folder_id: targetFolderId ?? null });
      await refreshData();
      if (targetFolderId != null) expandAncestors(targetFolderId);
      if (state.activeView === 'editor') { updatePaperMeta(); renderTabs(); } else renderLibrary();
      toast(targetFolderId == null ? '已移到「我的文件」' : '已移动', 'success', 1800);
    } catch (e) { toast(e.message || '移动失败', 'error'); }
  }
  app.moveItem = moveItem;
  async function deleteNoteById(id) {
    const meta = noteMeta(id); if (!meta) return;
    const yes = await confirmDialog({ title: '删除笔记', message: `确定删除「${meta.title || '未命名笔记'}」吗？这篇笔记的正文、图片行与文字集将一并移除，无法撤销。`, confirmText: '删除笔记', danger: true });
    if (!yes) return;
    const idx = state.openTabs.indexOf(id); const wasActive = state.activeView === 'editor' && state.activeNoteId === id;
    if (wasActive) { if (LNEditor.activeRowId) LNEditor.exitRowEdit(); LNEditor.closeFind(); }
    state.untouchedNew.delete(id);
    state.dirty = false; clearTimeout(state.saveTimer); state.saveTimer = null;
    try {
      await api('delete_note', { id });
      state.openTabs = state.openTabs.filter((t) => t !== id);
      if (wasActive) { state.note = null; state.activeNoteId = null; state.savedAt = null; }
      await refreshData();
      if (wasActive) { const next = state.openTabs[idx] ?? state.openTabs[idx - 1] ?? null; saveUiStateNow(); if (next != null) await openNote(next); else await showHome(); }
      else { saveUiStateNow(); if (state.activeView !== 'editor') renderLibrary(); renderTabs(); }
      toast('笔记已删除', 'success');
    } catch (e) { toast(e.message || '删除失败', 'error'); }
  }
  async function deleteFolderById(id) {
    const f = state.folders.find((x) => x.id === id); if (!f) return;
    const yes = await confirmDialog({ title: '删除文件夹', message: `删除文件夹「${f.name}」？里面的文档和子文件夹会移动到上一级，不会被删除。`, confirmText: '删除文件夹', danger: true });
    if (!yes) return;
    const parent = f.parent_id ?? null; const affected = descendantIds(id);
    try {
      await api('delete_folder', { id }); await refreshData();
      if (state.libraryFolder != null && affected.has(state.libraryFolder)) state.libraryFolder = parent;
      if (state.activeView === 'editor') { updatePaperMeta(); renderTabs(); } else { if (state.libraryFolder == null) state.activeView = 'home'; renderLibrary(); }
      toast('文件夹已删除，内容已移到上一级', 'success');
    } catch (e) { toast(e.message || '删除文件夹失败', 'error'); }
  }
  function openFolderMenu(id) {
    const f = state.folders.find((x) => x.id === id); if (!f) return null;
    return [
      { label: '打开文件夹', icon: 'folderOpen', action: () => showLibrary(id) },
      { label: '新建子文件夹…', icon: 'folderPlus', action: () => promptNewFolder(id) },
      { label: '重命名…', icon: 'edit', action: () => promptRenameFolder(f) },
      { label: '移动到…', icon: 'files', action: () => openMoveDialog('folder', id) },
      { sep: true },
      { label: '删除文件夹', icon: 'trash', danger: true, action: () => deleteFolderById(id) },
    ];
  }
  function openNoteMenu(id) {
    const n = noteMeta(id); if (!n) return null;
    return [
      { label: '打开笔记', icon: 'fileText', action: () => openNote(id) },
      { label: '重命名…', icon: 'edit', action: () => promptRenameNote(n) },
      { label: '移动到…', icon: 'folderOpen', action: () => openMoveDialog('note', id) },
      { label: '导出…', icon: 'export', action: () => openExportModal(id) },
      { label: '记录/查看编辑时间…', icon: 'clock', action: () => openEditRecordDialog(id) },
      { sep: true },
      { label: '删除笔记', icon: 'trash', danger: true, action: () => deleteNoteById(id) },
    ];
  }

  /* --------------------------------- Drag/drop ------------------------------ */
  function clearDropHighlights() { $$('.is-drop-over').forEach((x) => x.classList.remove('is-drop-over')); }
  function setupLibraryDnD() {
    const root = $('#libraryView');
    root.addEventListener('dragstart', (e) => {
      const note = e.target.closest && e.target.closest('[data-note-card]');
      const fold = e.target.closest && e.target.closest('[data-folder-card], .tree-row[draggable="true"]');
      let kind, id, label;
      if (note) { kind = 'note'; id = Number(note.dataset.noteCard); const m = noteMeta(id); label = (m && m.title) || '笔记'; note.classList.add('is-dragging'); }
      else if (fold) { kind = 'folder'; const fc = fold.dataset.folderCard || fold.dataset.treeFolder; id = Number(fc); const f = state.folders.find((x) => x.id === id); label = f ? f.name : '文件夹'; fold.classList.add('is-dragging'); }
      else return;
      state.dragInfo = { kind, id, el: note || fold };
      try { e.dataTransfer.setData('application/x-lifenotes-item', JSON.stringify({ kind, id })); e.dataTransfer.setData('text/plain', label); e.dataTransfer.effectAllowed = 'move'; } catch (err) {}
      const ghost = document.createElement('div'); ghost.className = 'drag-ghost'; ghost.innerHTML = icon(kind === 'folder' ? 'folder' : 'fileText') + `<span>${esc(label)}</span>`; document.body.appendChild(ghost);
      try { e.dataTransfer.setDragImage(ghost, 16, 18); } catch (err) {}
      setTimeout(() => ghost.remove(), 0);
    });
    root.addEventListener('dragend', () => { clearDropHighlights(); if (state.dragInfo && state.dragInfo.el) state.dragInfo.el.classList.remove('is-dragging'); state.dragInfo = null; });
    root.addEventListener('dragover', (e) => {
      if (!state.dragInfo) return;
      const target = e.target.closest && e.target.closest('.tree-row, [data-folder-card]');
      if (!target) return;
      let targetId = target.dataset.treeFolder === 'root' ? null : Number(target.dataset.treeFolder || target.dataset.folderCard);
      if (state.dragInfo.kind === 'folder' && (targetId === state.dragInfo.id || (targetId != null && descendantIds(state.dragInfo.id).has(targetId)))) return;
      e.preventDefault(); e.dataTransfer.dropEffect = 'move';
      clearDropHighlights(); target.classList.add('is-drop-over');
    });
    root.addEventListener('dragleave', (e) => { if (!root.contains(e.relatedTarget)) clearDropHighlights(); });
    root.addEventListener('drop', (e) => {
      if (!state.dragInfo) return;
      const target = e.target.closest && e.target.closest('.tree-row, [data-folder-card]'); if (!target) return;
      e.preventDefault(); clearDropHighlights();
      const targetId = target.dataset.treeFolder === 'root' ? null : Number(target.dataset.treeFolder || target.dataset.folderCard);
      const info = state.dragInfo; state.dragInfo = null; if (info.el) info.el.classList.remove('is-dragging');
      moveItem(info.kind, info.id, targetId);
    });
  }

  /* ------------------------------ Search flow ------------------------------ */
  function focusGlobalSearch() { const el = $('#globalSearchInput'); if (el) { el.focus(); el.select(); } }
  function onSearchInput(value) {
    state.searchDraft = value;
    const searchClearBtn = $('.search-clear'); // update button without rebuilding input
    const wrap = $('#globalSearchInput') && $('#globalSearchInput').closest('.global-search');
    if (wrap) { let btn = wrap.querySelector('.search-clear'); if (value && !btn) { btn = document.createElement('button'); btn.type = 'button'; btn.className = 'search-clear'; btn.dataset.action = 'clear-search'; btn.setAttribute('aria-label', '清空搜索'); btn.innerHTML = icon('close'); wrap.insertBefore(btn, wrap.querySelector('.kbd-hint')); } else if (!value && btn) btn.remove(); }
    clearTimeout(state.searchTimer);
    if (!value.trim()) { state.searchResults = null; state.searchPending = false; state.searchSeq++; renderLibraryContent(); return; }
    state.searchPending = true; state.searchSeq++; const seq = state.searchSeq;
    state.searchTimer = setTimeout(async () => {
      try {
        const res = await api('search', { query: value.trim(), folder_id: state.activeView === 'folder' ? state.libraryFolder : null, recursive: true });
        if (seq !== state.searchSeq || state.searchDraft !== value) return;
        state.searchResults = res.results || []; state.searchPending = false; renderLibraryContent();
      } catch (e) { if (seq === state.searchSeq) { state.searchPending = false; state.searchResults = []; toast(e.message || '搜索失败', 'error'); renderLibraryContent(); } }
    }, 190);
    if (state.searchResults != null) { renderLibraryContent(); }
  }

  /* --------------------------------- Modals --------------------------------- */
  function modalShell(o) {
    return `<div class="modal-accent"></div><div class="modal-head">${o.icon !== false ? `<span class="modal-head-icon">${icon(o.icon || 'sparkles')}</span>` : ''}<div class="modal-head-text">${o.kicker === false ? '' : `<div class="modal-kicker">${esc(o.kicker || 'LIFENOTES')}</div>`}<h2 class="modal-title" id="modalTitle">${esc(o.title || '')}</h2>${o.subtitle ? `<p class="modal-sub">${esc(o.subtitle)}</p>` : ''}</div><button class="modal-x" type="button" data-modal-x aria-label="关闭">${icon('close')}</button></div><div class="modal-body">${o.body || ''}</div>${o.footer !== false ? `<div class="modal-foot">${o.footer || `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-modal-cancel>关闭</button>`}</div>` : ''}`;
  }
  function showModal(opts) {
    closeContextMenu(); closePopover();
    const root = $('#modalRoot');
    root.innerHTML = `<div class="modal-backdrop" data-modal-backdrop><div class="modal-panel ${opts.size || ''}" role="dialog" aria-modal="true" aria-labelledby="modalTitle">${modalShell(opts)}</div></div>`;
    const panel = root.querySelector('.modal-panel');
    state.modal = { onCancel: opts.onCancel || null, opts };
    panel.addEventListener('mousedown', (e) => { if (e.target.closest('[data-modal-x],[data-modal-cancel]')) { closeModal(); } });
    const backdrop = root.querySelector('[data-modal-backdrop]'); backdrop.addEventListener('mousedown', (e) => { if (e.target === backdrop) closeModal(); });
    if (opts.onMount) opts.onMount(panel);
    return panel;
  }
  function closeModal() {
    const m = state.modal; state.modal = null; $('#modalRoot').innerHTML = '';
    if (m && m.onCancel) { const cb = m.onCancel; m.onCancel = null; try { cb(); } catch (e) {} }
  }
  function resolveModal(value) { state.modal = null; $('#modalRoot').innerHTML = ''; return value; }
  function confirmDialog({ title, message, confirmText = '确定', danger = false, iconName = 'info' }) {
    return new Promise((resolve) => {
      let done = false;
      showModal({
        icon: iconName, title, size: 'is-small', kicker: '请确认', body: `<p class="modal-sub" style="margin:2px 0 2px;color:#594535;font-size:13px;line-height:1.85">${esc(message).replace(/\n/g, '<br>')}</p>`,
        footer: `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-confirm-cancel>取消</button><button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" type="button" data-confirm-ok>${esc(confirmText)}</button>`,
        onCancel: () => { if (!done) { done = true; resolve(false); } },
        onMount: (panel) => {
          panel.querySelector('[data-confirm-cancel]').addEventListener('click', () => { done = true; resolveModal(); resolve(false); });
          panel.querySelector('[data-confirm-ok]').addEventListener('click', () => { done = true; resolveModal(); resolve(true); });
          setTimeout(() => { const b = panel.querySelector('[data-confirm-ok]'); if (b) b.focus(); }, 20);
        }
      });
    });
  }
  app.confirmDialog = confirmDialog;
  app.captionDialog = function ({ initial = '', isNew = false }) {
    return new Promise((resolve) => {
      let done = false; let ta = null;
      showModal({
        icon: false, kicker: false, title: '图片说明', size: 'is-caption', footer: false,
        body: `<textarea class="caption-input" id="captionInput" spellcheck="false" aria-label="图片说明">${esc(initial)}</textarea>`,
        onCancel: () => { if (!done) { done = true; resolve(ta ? ta.value : initial); } },
        onMount: (panel) => {
          ta = panel.querySelector('#captionInput');
          setTimeout(() => { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }, 30);
          ta.addEventListener('keydown', (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); if (!done) { done = true; resolveModal(); resolve(ta.value); } }
          });
        }
      });
    });
  };

  function promptDialog({ title, kicker = 'LIFENOTES', subtitle = '', label = '', value = '', placeholder = '', confirmText = '确定', iconName = 'edit', maxLength = 80, hint = '' }) {
    return new Promise((resolve) => {
      let done = false;
      showModal({
        icon: iconName, title, kicker, subtitle, size: 'is-small',
        body: `<div class="field"><label class="field-label" for="promptInput">${esc(label)}</label><input class="text-input" id="promptInput" type="text" maxlength="${maxLength}" value="${esc(value)}" placeholder="${esc(placeholder)}" autocomplete="off" spellcheck="false">${hint ? `<div class="field-hint">${esc(hint)}</div>` : ''}</div>`,
        footer: `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-prompt-cancel>取消</button><button class="btn btn-primary" type="button" data-prompt-ok>${esc(confirmText)}</button>`,
        onCancel: () => { if (!done) { done = true; resolve(null); } },
        onMount: (panel) => {
          const input = panel.querySelector('#promptInput'); setTimeout(() => { input.focus(); input.select(); }, 30);
          const submit = () => { const v = input.value.trim(); if (!v) { input.focus(); input.classList.add('shake'); setTimeout(() => input.classList.remove('shake'), 350); return; } if (done) return; done = true; resolveModal(); resolve(v); };
          panel.querySelector('[data-prompt-ok]').addEventListener('click', submit);
          panel.querySelector('[data-prompt-cancel]').addEventListener('click', () => { if (done) return; done = true; resolveModal(); resolve(null); });
          input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); submit(); } });
        }
      });
    });
  }
  app.promptDialog = promptDialog;

  async function promptNewFolder(parentId) {
    const parentName = parentId == null ? '我的文件' : folderPathText(parentId);
    const name = await promptDialog({ title: parentId == null ? '新建大文件夹' : '新建子文件夹', kicker: '书房目录', subtitle: `位置：${parentName}`, label: '文件夹名称', placeholder: '给这一章起个名字…', confirmText: '创建文件夹', iconName: 'folderPlus' });
    if (name == null) return;
    try { const res = await api('create_folder', { name, parent_id: parentId ?? null }); state.expandedFolders.add(res.id); if (parentId != null) expandAncestors(parentId); await refreshData(); if (state.activeView === 'editor') { updatePaperMeta(); } else renderLibrary(); toast('文件夹已创建', 'success'); }
    catch (e) { toast(e.message || '创建文件夹失败', 'error'); }
  }
  async function promptRenameFolder(f) {
    const name = await promptDialog({ title: '重命名文件夹', label: '文件夹名称', value: f.name, confirmText: '保存名称', iconName: 'folder' });
    if (name == null || name === f.name) return;
    try { await api('rename_folder', { id: f.id, name }); await refreshData(); if (state.activeView === 'editor') updatePaperMeta(); else renderLibrary(); toast('名称已更新', 'success'); } catch (e) { toast(e.message || '重命名失败', 'error'); }
  }
  async function promptRenameNote(n) {
    const title = await promptDialog({ title: '重命名笔记', label: '笔记标题', value: n.title, confirmText: '保存标题', iconName: 'fileText', maxLength: 240 });
    if (title == null || title === n.title) return;
    try {
      const full = await api('get_note', { id: n.id });
      await api('save_note', { id: n.id, title, html: full.note.content_html, text: full.note.content_text });
      state.untouchedNew.delete(n.id);
      await refreshData(); if (state.activeView === 'editor' && state.note && state.note.id === n.id) { state.note.title = title; LNEditor.titleInput.value = title; updateTabTitle(n.id, title); updatePaperMeta(); } else renderLibrary(); renderTabs(); toast('标题已更新', 'success');
    } catch (e) { toast(e.message || '重命名失败', 'error'); }
  }
  function openMoveDialog(kind, id) {
    const isFolder = kind === 'folder'; const current = isFolder ? state.folders.find((f) => f.id === id) : noteMeta(id); if (!current) return;
    const currentParent = isFolder ? (current.parent_id ?? null) : (current.group_id ?? null);
    const excluded = isFolder ? descendantIds(id) : new Set();
    const folders = state.folders.filter((f) => !excluded.has(f.id));
    const options = [{ id: null, name: '我的文件（根目录）', depth: 0 }];
    const walk = (pid, depth) => { for (const f of folders.filter((x) => (x.parent_id ?? null) === pid).sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || a.id - b.id)) { options.push({ id: f.id, name: f.name, depth }); walk(f.id, depth + 1); } };
    walk(null, 1); let selected = currentParent;
    const body = `<p class="modal-sub" style="margin:0 0 13px">把${isFolder ? '文件夹' : '笔记'}「${esc(current.title || current.name)}」移动到：</p><div class="move-list" role="listbox">${options.map((o) => `<button type="button" class="move-option ${o.id === selected ? 'is-selected' : ''}" data-move-target="${o.id == null ? 'root' : o.id}" style="--depth:${o.depth}">${icon(o.id == null ? 'home' : 'folder')}<span>${esc(o.name)}</span>${o.id === currentParent ? '<em>当前位置</em>' : ''}</button>`).join('')}</div>`;
    showModal({
      icon: 'folderOpen', title: `移动${isFolder ? '文件夹' : '笔记'}`, kicker: '整理位置', size: 'is-small', body,
      footer: `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-move-cancel>取消</button><button class="btn btn-primary" type="button" data-move-ok>移动到这里</button>`,
      onMount: (panel) => {
        const list = panel.querySelector('.move-list');
        list.addEventListener('click', (e) => { const btn = e.target.closest('[data-move-target]'); if (!btn) return; $$('.move-option', list).forEach((b) => b.classList.remove('is-selected')); btn.classList.add('is-selected'); selected = btn.dataset.moveTarget === 'root' ? null : Number(btn.dataset.moveTarget); });
        panel.querySelector('[data-move-cancel]').addEventListener('click', () => closeModal());
        panel.querySelector('[data-move-ok]').addEventListener('click', async () => { try { await api(isFolder ? 'move_folder' : 'move_note', isFolder ? { id, parent_id: selected } : { id, folder_id: selected }); resolveModal(); if (selected != null) expandAncestors(selected); await refreshData(); if (state.activeView === 'editor') { updatePaperMeta(); renderTabs(); } else renderLibrary(); toast('已移动', 'success'); } catch (e) { toast(e.message || '移动失败', 'error'); } });
      }
    });
  }
  function openShortcutsModal() {
    const rows = [
      ['基本', [['新建笔记', ['Ctrl', 'N']], ['保存当前笔记', ['Ctrl', 'S']], ['新建标签 / 关闭标签', ['Ctrl', 'W']], ['切换下一个 / 上一个标签', ['Ctrl', 'Tab']], ['跳到第 1–9 个标签', ['Ctrl', '1…9']], ['快捷键说明', ['F1']]]],
      ['编辑', [['粗体 / 斜体 / 下划线', ['Ctrl', 'B / I / U']], ['撤销 / 重做', ['Ctrl', 'Z / Y']], ['查找本文', ['Ctrl', 'F']], ['全局搜索', ['Ctrl', 'K']], ['插入表格', ['Ctrl', 'T']], ['插入图片行', ['Ctrl', 'Shift', 'I']], ['插入文字集', ['Ctrl', 'Shift', 'K']]]],
      ['视图与图片行', [['放大 / 缩小 / 恢复 100%', ['Ctrl', '+ / − / 0']], ['鼠标滚轮缩放整页', ['Ctrl', '滚轮']], ['退出图片行编辑 / 关闭弹层', ['Esc']], ['删除图片行中选中的图片', ['Delete']], ['画布内撤销 / 重做', ['Ctrl', 'Z / Y']]]],
    ];
    const html = rows.map(([section, items]) => `<div class="shortcut-section">${esc(section)}</div>` + items.map(([label, keys]) => `<div class="shortcut-row"><span>${esc(label)}</span><span>${keys.map((k) => `<kbd>${esc(k)}</kbd>`).join('')}</span></div>`).join('')).join('');
    showModal({ icon: 'keyboard', title: '快捷键', kicker: '从容书写', subtitle: '在正文中按下这些组合键可以更快完成操作。', size: 'is-wide', body: `<div class="shortcut-grid">${html}</div>`, footer: `<span class="foot-spacer"></span><span class="foot-hint">提示：Ctrl+滚轮 只缩放页面，不会改变保存的字号</span><button class="btn btn-primary" type="button" data-modal-x>知道了</button>` });
  }
  function openTableDialog() {
    LNEditor.captureRange();
    let rows = 3, cols = 3;
    const body = `<div class="table-size-row"><div><div class="field-label">行数</div><div class="number-field"><button type="button" class="number-step" data-step="rows" data-delta="-1">−</button><input id="tableRows" type="number" min="1" max="20" value="3" aria-label="行数"><button type="button" class="number-step" data-step="rows" data-delta="1">+</button></div></div><div><div class="field-label">列数</div><div class="number-field"><button type="button" class="number-step" data-step="cols" data-delta="-1">−</button><input id="tableCols" type="number" min="1" max="12" value="3" aria-label="列数"><button type="button" class="number-step" data-step="cols" data-delta="1">+</button></div></div></div><div class="table-preview-wrap"><div id="tablePreview" class="table-preview"></div></div><div class="field-hint" style="margin-top:10px">插入后，在任意单元格上点右键可以增删行列或整个表格。</div>`;
    showModal({
      icon: 'table', title: '插入表格', kicker: '插入内容', size: 'is-small', body,
      footer: `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-modal-cancel>取消</button><button class="btn btn-primary" type="button" id="tableInsertBtn">插入表格</button>`,
      onMount: (panel) => {
        const ri = panel.querySelector('#tableRows'), ci = panel.querySelector('#tableCols'), preview = panel.querySelector('#tablePreview');
        const draw = () => { rows = clamp(parseInt(ri.value || '3', 10) || 3, 1, 20); cols = clamp(parseInt(ci.value || '3', 10) || 3, 1, 12); ri.value = rows; ci.value = cols; preview.style.gridTemplateColumns = `repeat(${cols}, 1fr)`; preview.innerHTML = Array.from({ length: rows * cols }, (_, i) => `<i class="${Math.floor(i / cols) === 0 ? 'h' : ''}"></i>`).join(''); };
        draw(); ri.addEventListener('input', draw); ci.addEventListener('input', draw);
        panel.addEventListener('click', (e) => { const st = e.target.closest('[data-step]'); if (!st) return; if (st.dataset.step === 'rows') ri.value = clamp(rows + Number(st.dataset.delta), 1, 20); else ci.value = clamp(cols + Number(st.dataset.delta), 1, 12); draw(); });
        panel.querySelector('#tableInsertBtn').addEventListener('click', () => { rows = clamp(parseInt(ri.value || '3', 10) || 3, 1, 20); cols = clamp(parseInt(ci.value || '3', 10) || 3, 1, 12); resolveModal(); LNEditor.insertTable(rows, cols); });
      }
    });
  }

  function openTextSetDialog(mode, id) {
    const existing = mode === 'edit' ? state.sets.get(id) : null;
    if (mode === 'edit' && !existing) { toast('这个文字集已经不存在', 'error'); return; }
    if (mode === 'new') LNEditor.captureRange();
    const initialTitle = existing ? existing.title || '' : '';
    const html = existing ? LNEditor.sanitizeForExport(existing.html || '') : '';
    const body = `<div class="field"><label class="field-label" for="textSetTitle">卡片标题 <span class="field-hint" style="margin:0">可留空，将自动取第一句</span></label><input class="text-input" id="textSetTitle" type="text" maxlength="80" value="${esc(initialTitle)}" placeholder="例如：拉片分析的完整讲稿"></div><div class="field"><div class="field-label">内容</div><div class="mini-editor-wrap"><div class="mini-toolbar"><button type="button" class="tb" data-mini="bold" aria-label="粗体"><span class="tb-text">B</span></button><button type="button" class="tb" data-mini="italic" aria-label="斜体"><span class="tb-italic">I</span></button><button type="button" class="tb" data-mini="underline" aria-label="下划线"><span class="tb-underline">U</span></button><span class="tb-sep"></span><button type="button" class="tb tb-wide" data-mini="clear">${icon('eraser')}<span>清除格式</span></button><span class="tb-spacer"></span><span class="tb-label">${icon('textSet')}<span>正文里只显示一张小卡片</span></span></div><div class="mini-editor" id="textSetEditor" contenteditable="true" spellcheck="false">${html || '<p><br></p>'}</div></div><div class="field-hint">保存后，大段资料会折叠成一张卡片；双击卡片可以再次展开编辑。</div></div>`;
    showModal({
      icon: 'textSet', title: mode === 'edit' ? '编辑文字集' : '新建文字集', kicker: '把大段资料折进口袋', size: 'is-wide', body,
      footer: `${mode === 'edit' ? `<button class="btn btn-ghost btn-small" type="button" id="textSetDelete" style="color:#a23d31">${icon('trash')}删除文字集</button>` : ''}<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-modal-cancel>取消</button><button class="btn btn-primary" type="button" id="textSetSave">${mode === 'edit' ? '保存修改' : '收进口袋'}</button>`,
      onMount: (panel) => {
        const title = panel.querySelector('#textSetTitle'), editor = panel.querySelector('#textSetEditor');
        panel.querySelector('.mini-toolbar').addEventListener('mousedown', (e) => { if (e.target.closest('button')) e.preventDefault(); });
        panel.querySelector('.mini-toolbar').addEventListener('click', (e) => { const btn = e.target.closest('[data-mini]'); if (!btn) return; editor.focus(); try { document.execCommand('styleWithCSS', false, true); } catch (err) {} const cmd = btn.dataset.mini; if (cmd === 'clear') document.execCommand('removeFormat'); else document.execCommand(cmd); });
        editor.addEventListener('keydown', (e) => { if (e.key === 'Tab') { e.preventDefault(); document.execCommand('insertText', false, '    '); } });
        panel.querySelector('#textSetSave').addEventListener('click', async () => {
          const t = title.value.trim(); const content = editor.innerHTML.trim();
          if (!stripText(content)) { editor.focus(); return; }
          try {
            const res = await api('save_text_set', { id: mode === 'edit' ? id : null, note_id: state.note ? state.note.id : null, title: t, html: content });
            resolveModal(); state.sets.set(res.set.id, res.set);
            if (mode === 'edit') { LNEditor.refreshTextSet(res.set); onContentChanged(); } else { LNEditor.insertTextSet(res.set); onContentChanged(); }
            toast(mode === 'edit' ? '文字集已更新' : '已收进文字集', 'success');
          } catch (e) { toast(e.message || '保存文字集失败', 'error'); }
        });
        const del = panel.querySelector('#textSetDelete');
        if (del) del.addEventListener('click', () => { resolveModal(); LNEditor.deleteTextSet(id); });
        setTimeout(() => title.focus(), 30);
      }
    });
  }
  function stripText(html) { const d = document.createElement('div'); d.innerHTML = html || ''; return (d.textContent || '').replace(/\u00a0/g, ' ').trim(); }
  async function editTextSet(id) {
    const entry = state.sets.get(id); if (!entry) { toast('这个文字集已经不存在', 'error'); return; }
    // The live text set in state may already contain the full html; make sure by reloading the current bundle lazily if absent.
    if (entry.html == null) { try { const b = await api('get_note', { id: state.note.id }); const s = (b.sets || []).find((x) => x.id === id); if (s) state.sets.set(id, s); } catch (e) {} }
    openTextSetDialog('edit', id);
  }
  app.editTextSet = editTextSet;

  /* -------------------------- Edit-time records --------------------------- */
  function todayLocalISO() {
    const d = new Date(); const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }
  function openEditRecordDialog(noteId) {
    const note = noteMeta(noteId); if (!note) { toast('这篇笔记已经不存在', 'error'); return; }
    let records = (note.edit_records || []).slice(); let editingId = null;
    const legacy = String(note.updated_at || '').slice(0, 10);
    const legacyDate = /^\d{4}-\d{2}-\d{2}$/.test(legacy) ? legacy : todayLocalISO();
    const body = `<div class="record-list" id="recordList"></div><div class="record-form" id="recordForm"><div class="record-form-title" id="recordFormTitle">新增一条编辑时间</div><div class="record-form-row"><div class="field record-date-field"><label class="field-label" for="editRecordDate">日期</label><input class="text-input" id="editRecordDate" type="date"></div><div class="record-desc-field"><label class="field-label" for="editRecordDesc">说明 <span class="field-hint" style="margin:0">可选</span></label><textarea class="text-area" id="editRecordDesc" maxlength="2000" placeholder="这条编辑时间想记下什么？例如：完成初稿、补充了图片行……"></textarea></div></div><div class="record-form-actions"><button class="btn btn-ghost btn-small" type="button" id="editRecordCancel" hidden>取消编辑</button><span class="foot-spacer"></span><button class="btn btn-primary btn-small" type="button" id="editRecordSave">添加记录</button></div><div class="field-hint" id="editRecordHint"></div></div>`;
    const footer = `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-modal-cancel>完成</button>`;
    showModal({
      icon: 'clock', title: '编辑时间记录', kicker: 'EDIT TIME',
      subtitle: `为「${note.title || '未命名笔记'}」记录多个编辑时间与说明，每条都可以单独修改或删除。`,
      size: 'is-records', body, footer,
      onMount: (panel) => {
        const listEl = panel.querySelector('#recordList'), dateInput = panel.querySelector('#editRecordDate'), descInput = panel.querySelector('#editRecordDesc');
        const saveBtn = panel.querySelector('#editRecordSave'), cancelBtn = panel.querySelector('#editRecordCancel'), formTitle = panel.querySelector('#recordFormTitle'), hint = panel.querySelector('#editRecordHint');
        const nextDefaultDate = () => records.length === 0 ? legacyDate : todayLocalISO();
        const resetForm = () => {
          editingId = null; formTitle.textContent = '新增一条编辑时间'; dateInput.value = nextDefaultDate(); descInput.value = '';
          saveBtn.textContent = '添加记录'; cancelBtn.hidden = true;
          hint.textContent = records.length === 0 ? '还没有记录。日期默认沿用卡片当前显示的日期，不会自动改成今天；也可以改成想记录的任意一天。' : '新增记录默认今天；也可以改成想记录的其他日期。';
        };
        const renderList = () => {
          if (!records.length) { listEl.innerHTML = '<div class="record-empty">还没有记录。</div>'; return; }
          listEl.innerHTML = records.map((r) => `<div class="record-item ${editingId === r.id ? 'is-editing' : ''}" data-record-id="${r.id}"><div class="record-item-head"><span class="record-item-date">${icon('clock')}<span>${esc(formatRecordDate(r.edited_at))}</span><span class="record-item-iso">${esc(String(r.edited_at).slice(0, 10))}</span></span><span class="record-item-actions"><button type="button" class="record-mini-btn" data-record-edit="${r.id}">编辑</button><button type="button" class="record-mini-btn is-danger" data-record-delete="${r.id}">删除</button></span></div>${r.description ? `<p class="record-item-desc">${esc(r.description).replace(/\n/g, '<br>')}</p>` : '<p class="record-item-desc is-empty">没有填写说明</p>'}</div>`).join('');
        };
        const syncNote = async () => {
          await refreshData(); if (state.activeView === 'editor') updatePaperMeta(); else renderLibrary();
          records = (noteMeta(noteId) && noteMeta(noteId).edit_records) || [];
        };
        listEl.addEventListener('click', async (e) => {
          const editBtn = e.target.closest('[data-record-edit]'), delBtn = e.target.closest('[data-record-delete]');
          if (editBtn) {
            const id = Number(editBtn.dataset.recordEdit); const r = records.find((x) => x.id === id); if (!r) return;
            editingId = id; dateInput.value = String(r.edited_at).slice(0, 10); descInput.value = r.description || '';
            formTitle.textContent = '编辑这条记录'; saveBtn.textContent = '保存修改'; cancelBtn.hidden = false;
            hint.textContent = '正在修改已有记录。改完后点“保存修改”；不会影响其他记录。'; renderList();
            dateInput.focus(); dateInput.scrollIntoView({ block: 'nearest' });
          } else if (delBtn) {
            const id = Number(delBtn.dataset.recordDelete); if (delBtn.disabled) return; delBtn.disabled = true;
            try {
              await api('delete_edit_record', { id }); await syncNote();
              if (editingId === id) resetForm(); renderList(); toast('已删除这条编辑时间记录', 'success');
            } catch (err) { delBtn.disabled = false; toast(err.message || '删除记录失败', 'error'); }
          }
        });
        saveBtn.addEventListener('click', async () => {
          const date = dateInput.value; if (!date) { dateInput.focus(); toast('请选择编辑时间', 'error'); return; }
          saveBtn.disabled = true;
          try {
            if (editingId != null) { await api('update_edit_record', { id: editingId, edited_at: date, description: descInput.value }); toast('编辑时间记录已更新', 'success'); }
            else { await api('create_edit_record', { note_id: noteId, edited_at: date, description: descInput.value }); toast('已添加一条编辑时间记录', 'success'); }
            await syncNote(); editingId = null; renderList(); resetForm();
            dateInput.focus();
          } catch (e) { toast(e.message || '保存编辑时间失败', 'error'); }
          finally { saveBtn.disabled = false; }
        });
        cancelBtn.addEventListener('click', () => { resetForm(); renderList(); dateInput.focus(); });
        resetForm(); renderList(); setTimeout(() => dateInput.focus(), 30);
      }
    });
  }
  app.openEditRecordDialog = openEditRecordDialog;

  /* --------------------------------- Exports -------------------------------- */
  function openExportModal(noteId) {
    const n = noteMeta(noteId) || (state.note && state.note.id === noteId ? state.note : null); if (!n) return;
    const body = `<div class="export-note-line">${icon('fileText')}<span>正在导出 <b>${esc(n.title || '未命名笔记')}</b> · ${esc(folderPathText(n.group_id))}</span></div><div class="format-cards"><button class="format-card" type="button" data-format="md"><span class="format-icon md">MD</span><span class="format-go">${icon('arrowUpRight')}</span><h3>Markdown</h3><p>保留标题、粗体、下划线、颜色、表格和图片；图片放在同名 _assets 目录。</p></button><button class="format-card" type="button" data-format="docx"><span class="format-icon doc">W</span><span class="format-go">${icon('arrowUpRight')}</span><h3>Word 文档</h3><p>生成标准 .docx，适合继续排版、打印或分享。图片行与文字集会渲染为图片。</p></button><button class="format-card" type="button" data-format="html"><span class="format-icon html">&lt;/&gt;</span><span class="format-go">${icon('arrowUpRight')}</span><h3>网页 HTML</h3><p>单文件、图片全部内嵌，双击即可用浏览器打开，适合直接分享给朋友。</p></button></div><div class="field-hint" style="margin-top:12px">导出的是当前已保存的笔记快照；木星书房会先自动保存再生成文件。</div>`;
    showModal({
      icon: 'export', title: '导出笔记', kicker: '带走这一页', subtitle: `选择一种格式 · ${n.title || '未命名笔记'}`, size: 'is-wide', body,
      footer: `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-modal-cancel>取消</button>`,
      onMount: (panel) => {
        $$('.format-card', panel).forEach((card) => card.addEventListener('click', () => { const format = card.dataset.format; resolveModal(); exportSingleNote(noteId, format); }));
      }
    });
  }
  app.openLightbox = function (src, label = '图片') {
    closeContextMenu(); closePopover(); closeModal();
    const root = $('#lightboxRoot');
    root.innerHTML = `<div class="lightbox" data-lightbox-backdrop><button class="lightbox-close" data-lightbox-close aria-label="关闭预览">×</button><div class="lightbox-img-wrap"><img src="${esc(src)}" alt="${esc(label)}"></div><div class="lightbox-bar"><span>${esc(label)}</span><span>·</span><span>点击空白处或按 Esc 关闭</span></div></div>`;
    state.lightboxOpen = true;
    root.querySelector('[data-lightbox-backdrop]').addEventListener('click', (e) => { if (e.target.closest('.lightbox-img-wrap') || e.target.closest('img')) return; closeLightbox(); });
  };
  function closeLightbox() { state.lightboxOpen = false; $('#lightboxRoot').innerHTML = ''; }

  async function exportSingleNote(noteId, format) {
    const meta = noteMeta(noteId); if (!meta) { toast('笔记不存在', 'error'); return; }
    if (state.activeView === 'editor' && state.note && state.note.id === noteId) await saveNow();
    const ext = format, labels = { md: ['Markdown', 'md', 'Markdown 文件'], docx: ['Word 文档', 'docx', 'Word 文档'], html: ['HTML', 'html', 'HTML 文件'] };
    const [friendly, e, label] = labels[format];
    let chosen;
    try { chosen = await api('choose_export_save', { default_name: LNExport.safeFilename(meta.title || '未命名笔记', e), ext: e, label }); } catch (err) { toast(err.message || '无法打开保存对话框', 'error'); return; }
    if (chosen.canceled) return;
    let targetPath = chosen.path; if (!targetPath.toLowerCase().endsWith('.' + e)) targetPath += '.' + e;
    const baseName = targetPath.split(/[\\/]/).pop().replace(new RegExp('\\.' + e + '$', 'i'), '') || '未命名笔记';
    const busy = toast(`正在生成 ${friendly}…`, 'info', 0);
    try {
      const bundle = await api('get_note', { id: noteId });
      const cache = new Map();
      const files = await LNExport.buildNoteFiles(bundle, format, baseName, cache);
      await api('write_export_bundle', { target_path: targetPath, target_is_dir: false, files: files.map((f) => ({ relative_path: f.relative_path, data_base64: LNExport.bufToBase64(f.bytes) })) });
      dismissToast(busy); toast(`已导出 ${friendly} · ${targetPath}`, 'success', 3600);
    } catch (err) { dismissToast(busy); toast(err.message || '导出失败', 'error'); }
  }
  app.exportSingleNote = exportSingleNote;
  function openBatchExportModal() {
    const inFolder = state.activeView === 'folder' && state.libraryFolder != null; const folder = inFolder ? state.folders.find((f) => f.id === state.libraryFolder) : null;
    const allCount = state.notes.length; if (!allCount) { toast('还没有可以导出的笔记', 'info'); return; }
    let includeSub = true; const directCount = folder ? state.notes.filter((n) => n.group_id === folder.id).length : allCount; const recursiveIds = folder ? descendantIds(folder.id) : null; const recursiveCount = folder ? state.notes.filter((n) => recursiveIds.has(n.group_id)).length : allCount;
    const body = `<div class="export-note-line">${icon('files')}<span>将批量导出 <b>${inFolder ? '文件夹「' + esc(folder.name) + '」' : '全部文件夹'}</b> 里的笔记。每篇笔记各自保留一份文件与图片资源。</span></div>${inFolder ? `<label class="set-row" style="padding:0 0 14px;cursor:pointer"><span class="set-row-text"><b>包含子文件夹</b><span>打开：${recursiveCount} 篇 · 关闭：仅当前文件夹的 ${directCount} 篇</span></span><input type="checkbox" id="batchIncludeSub" checked style="width:18px;height:18px;accent-color:#b25832"></label>` : ''}<div class="format-cards"><button class="format-card" type="button" data-format="md"><span class="format-icon md">MD</span><span class="format-go">${icon('arrowUpRight')}</span><h3>Markdown</h3><p>每篇 .md 配一个 _assets 图片目录，适合迁移与二次编辑。</p></button><button class="format-card" type="button" data-format="docx"><span class="format-icon doc">W</span><span class="format-go">${icon('arrowUpRight')}</span><h3>Word 文档</h3><p>每篇生成 .docx，图片行与文字集渲染为图片，适合打印归档。</p></button><button class="format-card" type="button" data-format="html"><span class="format-icon html">&lt;/&gt;</span><span class="format-go">${icon('arrowUpRight')}</span><h3>网页 HTML</h3><p>每篇生成一个自包含 HTML，图片内嵌，打开即可阅读。</p></button></div>`;
    showModal({
      icon: 'export', title: '批量导出', kicker: '把书房装进一个文件夹', subtitle: `共 ${allCount} 篇笔记 · 导出前会自动保存当前笔记`, size: 'is-wide', body,
      footer: `<span class="foot-spacer"></span><button class="btn btn-soft" type="button" data-modal-cancel>取消</button>`,
      onMount: (panel) => {
        const cb = panel.querySelector('#batchIncludeSub'); if (cb) cb.addEventListener('change', () => { includeSub = cb.checked; });
        $$('.format-card', panel).forEach((card) => card.addEventListener('click', () => { const format = card.dataset.format; const sub = cb ? cb.checked : true; resolveModal(); batchExport(format, folder ? folder.id : null, sub); }));
      }
    });
  }
  app.openBatchExportModal = openBatchExportModal;
  async function batchExport(format, folderId, includeSub) {
    if (state.batchRunning) return;
    await saveNow();
    let notes = state.notes.slice();
    if (folderId != null) { const ids = includeSub ? descendantIds(folderId) : new Set([folderId]); notes = notes.filter((n) => ids.has(n.group_id)); }
    if (!notes.length) { toast('这个范围里没有可导出的笔记', 'info'); return; }
    let chosen; try { chosen = await api('choose_folder', { title: '选择批量导出的目标文件夹' }); } catch (e) { toast(e.message || '无法选择文件夹', 'error'); return; }
    if (chosen.canceled) return;
    const folder = chosen.path;
    state.batchRunning = true; state.batchCancel = false;
    const formats = { md: ['Markdown', 'md'], docx: ['Word 文档', 'docx'], html: ['HTML', 'html'] };
    showModal({
      icon: 'export', title: `正在导出 ${formats[format][0]}`, kicker: '批量导出', size: 'is-small', subtitle: `共 ${notes.length} 篇 → ${folder}`, footer: `<span class="foot-spacer"></span><button class="btn btn-soft btn-small" type="button" id="batchStopBtn">停止导出</button>`,
      body: `<div class="export-progress"><div class="progress-track"><div class="progress-fill" id="batchProgressFill" style="width:0%"></div></div><div class="progress-text"><span id="batchProgressLabel">准备中…</span><span id="batchProgressCount">0 / ${notes.length}</span></div></div><div id="batchSummary" style="margin-top:14px"></div>`,
      onCancel: () => { state.batchCancel = true; },
      onMount: (panel) => { panel.querySelector('#batchStopBtn').addEventListener('click', () => { state.batchCancel = true; }); }
    });
    const used = new Map(); const failures = []; let success = 0;
    const cache = new Map();
    for (let i = 0; i < notes.length; i++) {
      if (state.batchCancel) break;
      const n = notes[i]; const fill = $('#batchProgressFill'), lbl = $('#batchProgressLabel'), cnt = $('#batchProgressCount');
      if (lbl) lbl.textContent = `正在生成：${n.title || '未命名笔记'}`; if (cnt) cnt.textContent = `${i} / ${notes.length}`; if (fill) fill.style.width = `${Math.round(i / notes.length * 100)}%`;
      try {
        const bundle = await api('get_note', { id: n.id });
        let base = LNExport.safeFilename(n.title || '未命名笔记', ''); const key = base.toLowerCase(); const num = (used.get(key) || 0) + 1; used.set(key, num); if (num > 1) base = `${base}_${num}`;
        const files = await LNExport.buildNoteFiles(bundle, format, base, cache);
        await api('write_export_bundle', { target_path: folder, target_is_dir: true, files: files.map((f) => ({ relative_path: f.relative_path, data_base64: LNExport.bufToBase64(f.bytes) })) });
        success++;
      } catch (e) { failures.push({ title: n.title || '未命名笔记', error: e.message || '导出失败' }); }
      await new Promise((r) => setTimeout(r, 0));
    }
    const fill = $('#batchProgressFill'), lbl = $('#batchProgressLabel'), cnt = $('#batchProgressCount'), stop = $('#batchStopBtn');
    if (fill) fill.style.width = '100%'; if (lbl) lbl.textContent = state.batchCancel ? '已停止' : '导出完成'; if (cnt) cnt.textContent = `${success} / ${notes.length}`; if (stop) stop.remove();
    const summary = $('#batchSummary');
    if (summary) summary.innerHTML = `<div class="set-block" style="margin:0;padding:12px 13px;border:1px solid #ead9c1;border-radius:12px;background:#faf2e5"><div class="set-block-title" style="margin-bottom:6px">成功 ${success} 篇${failures.length ? ` · 失败 ${failures.length} 篇` : ''}</div><div class="field-hint">目标文件夹：<span style="word-break:break-all">${esc(folder)}</span></div>${failures.length ? `<div class="field-hint" style="color:#a23d31">${failures.slice(0, 5).map((f) => esc(f.title) + '：' + esc(f.error)).join('<br>')}</div>` : ''}</div>`;
    const foot = $('#modalRoot .modal-foot'); if (foot) foot.insertAdjacentHTML('afterbegin', '<span class="foot-spacer"></span><button class="btn btn-primary" type="button" id="batchCloseBtn">完成</button>'); const bclose = $('#batchCloseBtn'); if (bclose) bclose.addEventListener('click', () => closeModal());
    state.modal && (state.modal.onCancel = null);
    state.batchRunning = false;
    toast(state.batchCancel ? `已停止，成功导出 ${success} 篇` : `批量导出完成：成功 ${success} 篇${failures.length ? '，失败 ' + failures.length + ' 篇' : ''}`, failures.length ? 'error' : 'success', 3800);
  }

  /* --------------------------------- Settings -------------------------------- */
  function openSettingsModal() {
    state.settingsTab = 'general';
    const cfg = state.config; const stats = state.stats || {};
    const nav = [['general', 'monitor', '界面与页面'], ['data', 'database', '数据与备份'], ['about', 'info', '关于木星书房']];
    const generalBody = `
      <div class="settings-pane ${state.settingsTab === 'general' ? 'is-active' : ''}" data-pane="general">
        <h3>界面与页面</h3><p class="pane-sub">调整纸张的宽度和启动习惯。这里的设置会立即生效，并随下一次打开继续保留。</p>
        <div class="set-block"><div class="set-block-title">纸张宽度</div><div class="preset-row" id="widthPresets">${[720, 820, 960, 1080].map((w) => `<button type="button" class="preset-chip ${cfg.page_width === w ? 'is-active' : ''}" data-width="${w}">${w} px</button>`).join('')}</div><div class="field-hint" style="margin-bottom:9px">固定页宽能让你在编辑时就看到导出后的行宽。默认 960 px，窗口变窄时会自动按可用宽度缩放显示。</div><div class="input-row" style="max-width:270px"><input class="text-input" id="customPageWidth" type="number" min="560" max="1200" step="10" value="${cfg.page_width}" aria-label="自定义页面宽度"><button class="btn btn-soft btn-small" type="button" id="applyPageWidth">应用宽度</button></div></div>
        <div class="set-block"><div class="set-block-title">阅读与习惯</div><div class="switch-row"><div class="set-row-text"><b>启动时恢复上次打开的标签</b><span>关闭程序时会记住已打开的标签和当前所在位置。</span></div><button type="button" class="switch ${cfg.restore_tabs ? 'is-on' : ''}" id="restoreTabsSwitch" role="switch" aria-checked="${cfg.restore_tabs}"></button></div><div class="switch-row"><div class="set-row-text"><b>自动保存</b><span>正文、标题、图片行和文字集修改后约 1 秒内写入本地数据库；Ctrl+S 可立即保存。</span></div><span class="status-dot" style="width:8px;height:8px;border-radius:50%;background:#8ca079"></span></div></div>
        <div class="set-block"><div class="set-block-title">缩放</div><div class="set-row"><div class="set-row-text"><b>当前整页缩放：${Math.round(cfg.zoom * 100)}%</b><span>Ctrl + 滚轮 或 Ctrl + = / − / 0 可随时调整；只影响显示，不改保存的字号。</span></div><button class="btn btn-soft btn-small" type="button" id="resetZoomBtn">恢复 100%</button></div></div>
      </div>`;
    const dataBody = `
      <div class="settings-pane ${state.settingsTab === 'data' ? 'is-active' : ''}" data-pane="data">
        <h3>数据与备份</h3><p class="pane-sub">所有笔记、图片行、文字集与图片都保存在同一个本地 SQLite 文件中。没有云端，也没有账号。</p>
        <div class="set-block"><div class="set-block-title">当前数据</div><div class="stat-grid"><div class="stat-tile"><b>${stats.notes ?? 0}</b><span>篇笔记</span></div><div class="stat-tile"><b>${stats.folders ?? 0}</b><span>个文件夹</span></div><div class="stat-tile"><b>${stats.images ?? 0}</b><span>张图片</span></div><div class="stat-tile"><b>${stats.rows ?? 0}</b><span>条图片行</span></div></div><div class="path-box">${esc(state.dataDir || '')}<br>${esc((stats.db_path || ''))}</div><div class="set-actions"><button class="btn btn-soft btn-small" type="button" data-settings-action="open-data-dir">${icon('folderOpen')}打开数据目录</button><button class="btn btn-soft btn-small" type="button" data-settings-action="change-data-dir">${icon('refresh')}更改数据目录…</button></div><div class="field-hint">数据库大小约 ${(Number(stats.db_size || 0) / 1024 / 1024).toFixed(2)} MB · 文字集 ${stats.sets ?? 0} 个。更改数据目录后需要重启程序；当前目录不会被删除。</div></div>
        <div class="set-block"><div class="set-block-title">备份与迁移</div><div class="set-actions"><button class="btn btn-primary btn-small" type="button" data-settings-action="backup-zip">${icon('shield')}备份数据（ZIP）</button><button class="btn btn-soft btn-small" type="button" data-settings-action="export-json">${icon('download')}导出全部（JSON）</button><button class="btn btn-soft btn-small" type="button" data-settings-action="import-json">${icon('upload')}导入 JSON</button></div><div class="field-hint">ZIP 备份同时包含数据库与一份可读 JSON 快照；JSON 导入采用“合并”方式，不会覆盖已有笔记。</div></div>
        <div class="set-block"><div class="set-block-title">整理素材</div><div class="set-row"><div class="set-row-text"><b>清理未被引用的数据</b><span>只删除没有出现在任何正文里的图片、图片行和文字集。删除笔记后可以运行一次来回收空间。</span></div><button class="btn btn-soft btn-small" type="button" data-settings-action="cleanup">${icon('eraser')}清理未引用素材</button></div></div>
        <div class="set-block"><div class="set-block-title">旧版升级说明</div><div class="field-hint">木星书房沿用 LifeNotes 2.x 的 SQLite schema v5 与 lnimg / lnrow / lnset 占位格式，可直接打开旧数据。旧版的 85% 整体缩放设置会在首次启动时迁移为标准 100% 页宽。</div></div>
      </div>`;
    const aboutBody = `
      <div class="settings-pane ${state.settingsTab === 'about' ? 'is-active' : ''}" data-pane="about">
        <h3>关于木星书房</h3><p class="pane-sub">LifeNotes 的第三次重构：把界面交给木星的颜色，把数据留在本地。</p>
        <div class="about-card"><img src="/assets/icon.png" alt="LifeNotes 木星图标"><div><h4>LifeNotes · 木星书房</h4><p>版本 ${esc(state.appVersion)} · 一个完全本地运行的生活点滴与经验笔记软件。</p><div class="about-tech"><span class="tech-pill">Rust 2024</span><span class="tech-pill">tao + wry / WebView2</span><span class="tech-pill">SQLite · bundled</span><span class="tech-pill">No Electron</span><span class="tech-pill">No Python runtime</span></div></div></div>
        <div class="set-block"><div class="set-block-title">这一版保留并重新打磨的功能</div><div class="about-legal">无限层级文件夹与卡片拖放 · 多标签与自动保存 · 富文本、列表、表格 · 图片行画布（移动、八向缩放、旋转、图层、说明、独立撤销）· 文字集卡片 · Markdown / Word / HTML 导出 · 批量导出 · 全局搜索与本文查找 · JSON 导入导出与 ZIP 备份。<br><br>界面采用木星云带的暖纸色、赭红色与琥珀金；选中文字使用柔和的琥珀底色。图片行左上角不再有突兀的“编辑”浮钮，所有编辑入口都收进右键菜单与图片行工具条。</div></div>
        <div class="set-block"><div class="set-block-title">数据位置</div><div class="path-box">数据目录：${esc(state.dataDir || '')}<br>配置目录：${esc(state.configDir || '')}</div><button class="btn btn-soft btn-small" type="button" data-settings-action="open-config-dir">${icon('folder')}打开配置目录</button></div>
        <div class="about-legal" style="text-align:center;margin-top:8px">Thanks for writing with LifeNotes. · 木星书房 3.1.1</div>
      </div>`;
    const body = `<div class="settings-layout"><nav class="settings-nav">${nav.map(([id, ic, label]) => `<button type="button" class="settings-nav-btn ${state.settingsTab === id ? 'is-active' : ''}" data-settings-tab="${id}">${icon(ic)}<span>${label}</span></button>`).join('')}</nav><div class="settings-panes">${generalBody}${dataBody}${aboutBody}</div></div>`;
    showModal({
      icon: 'settings', title: '设置', kicker: 'LIFENOTES · PREFERENCES', size: 'is-xl', body,
      footer: `<span class="foot-hint">所有更改都会保存在本机配置目录</span><span class="foot-spacer"></span><button class="btn btn-primary" type="button" data-modal-x>完成</button>`,
      onMount: (panel) => {
        $$('.settings-nav-btn', panel).forEach((btn) => btn.addEventListener('click', () => {
          $$('.settings-nav-btn', panel).forEach((b) => b.classList.remove('is-active')); btn.classList.add('is-active');
          $$('.settings-pane', panel).forEach((p) => p.classList.toggle('is-active', p.dataset.pane === btn.dataset.settingsTab));
        }));
        const presets = panel.querySelector('#widthPresets');
        if (presets) presets.addEventListener('click', (e) => { const b = e.target.closest('[data-width]'); if (!b) return; applyPageWidth(Number(b.dataset.width)); $$('.preset-chip', presets).forEach((x) => x.classList.toggle('is-active', x === b)); const inp = panel.querySelector('#customPageWidth'); if (inp) inp.value = state.config.page_width; });
        const apply = panel.querySelector('#applyPageWidth'); if (apply) apply.addEventListener('click', () => { const inp = panel.querySelector('#customPageWidth'); const w = clamp(parseInt(inp.value || '960', 10) || 960, 560, 1200); inp.value = w; applyPageWidth(w); $$('.preset-chip', panel).forEach((x) => x.classList.toggle('is-active', Number(x.dataset.width) === w)); });
        const sw = panel.querySelector('#restoreTabsSwitch'); if (sw) sw.addEventListener('click', () => { state.config.restore_tabs = !state.config.restore_tabs; sw.classList.toggle('is-on', state.config.restore_tabs); sw.setAttribute('aria-checked', String(state.config.restore_tabs)); saveUiStateNow(); });
        const rz = panel.querySelector('#resetZoomBtn'); if (rz) rz.addEventListener('click', () => { applyZoom(1); closeModal(); openSettingsModal(); });
        panel.addEventListener('click', (e) => { const btn = e.target.closest('[data-settings-action]'); if (!btn) return; handleSettingsAction(btn.dataset.settingsAction); });
      }
    });
  }
  async function handleSettingsAction(action) {
    if (action === 'open-data-dir') { api('open_data_dir').catch((e) => toast(e.message, 'error')); return; }
    if (action === 'open-config-dir') { api('open_config_dir').catch((e) => toast(e.message, 'error')); return; }
    if (action === 'change-data-dir') {
      try {
        const res = await api('choose_data_dir', {});
        if (res.canceled) return;
        closeModal();
        confirmDialog({ title: '数据目录已更改', message: `新的数据目录是：\n${res.path}\n\n需要重启 LifeNotes 才会切换到新目录。现在重启吗？`, confirmText: '立即重启', iconName: 'refresh' }).then(async (yes) => { if (yes) { try { await api('request_restart'); } catch (e) { toast(e.message, 'error'); } } else toast('新目录已保存，下次启动时生效', 'info', 3400); });
      } catch (e) { toast(e.message || '更改数据目录失败', 'error'); }
      return;
    }
    if (action === 'backup-zip') { toast('请选择 ZIP 备份的保存位置…', 'info', 1800); try { const res = await api('backup_zip', {}); if (res.canceled) return; toast('数据备份已保存 · ' + res.path, 'success', 4200); } catch (e) { toast(e.message || '备份失败', 'error'); } return; }
    if (action === 'export-json') { try { const res = await api('export_json', {}); if (res.canceled) return; toast(`已导出全部数据（${res.notes ?? ''} 篇笔记）`, 'success', 3000); } catch (e) { toast(e.message || '导出 JSON 失败', 'error'); } return; }
    if (action === 'import-json') {
      try { const res = await api('import_json', {}); if (res.canceled) return; closeModal(); await refreshData(); if (state.activeView === 'editor') { updatePaperMeta(); } else renderLibrary(); toast(`导入完成：新增 ${res.notes ?? 0} 篇笔记、${res.groups ?? 0} 个文件夹`, 'success', 4200); } catch (e) { toast(e.message || '导入失败', 'error'); }
      return;
    }
    if (action === 'cleanup') {
      closeModal();
      const yes = await confirmDialog({ title: '清理未引用素材', message: '只清理没有出现在任何正文里的图片、图片行和文字集。这个操作无法撤销，建议先做一次 ZIP 备份。要继续吗？', confirmText: '清理素材', danger: true, iconName: 'eraser' });
      if (!yes) return;
      try { const res = await api('cleanup_unused', {}); await refreshData(); toast(`已清理 ${res.images || 0} 张图片、${res.rows || 0} 条图片行、${res.sets || 0} 个文字集`, 'success', 3600); if (state.activeView !== 'editor') renderLibrary(); } catch (e) { toast(e.message || '清理失败', 'error'); }
    }
  }

  /* -------------------------------- Colors / blocks ------------------------- */
  function openColorPopover(anchor) {
    const cur = normalizeColorHex(LNEditor.getToolbarState().color || '#2f2118');
    const html = `<div class="popover-label">文字颜色</div><div class="color-grid">${COLORS.map((c) => `<button type="button" class="color-swatch ${c.toLowerCase() === cur ? 'is-active' : ''}" data-color="${c}" style="background:${c}" aria-label="${c}" aria-pressed="${c.toLowerCase() === cur}"></button>`).join('')}</div><div class="popover-hint">先选中文字，再点色块。浅色适合在深色引用或代码块里使用。</div>`;
    const pop = openPopover(anchor, html, (root) => {
      root.addEventListener('mousedown', (e) => e.preventDefault());
      root.addEventListener('click', (e) => { const b = e.target.closest('[data-color]'); if (!b) return; const c = b.dataset.color; closePopover(); LNEditor.exec('foreColor', c); });
    }, 238);
    return pop;
  }
  function openBlockPopover(anchor) {
    const cur = LNEditor.getToolbarState().block || 'p';
    const items = [['p', '正文', 'Aa'], ['h1', '标题 1', 'H1'], ['h2', '标题 2', 'H2'], ['h3', '小标题', 'H3'], ['blockquote', '引用', '“']];
    const html = `<div class="menu-label">段落样式</div><div class="menu-list style-list">${items.map(([tag, label, prev]) => `<button type="button" class="menu-item style-item ${(cur === tag || (cur === 'div' && tag === 'p')) ? 'is-active' : ''}" data-block="${tag}"><span class="style-preview">${esc(prev)}</span><span>${esc(label)}</span>${cur === tag ? `<span class="menu-shortcut">${icon('check')}</span>` : ''}</button>`).join('')}</div>`;
    openPopover(anchor, html, (root) => {
      root.addEventListener('mousedown', (e) => e.preventDefault());
      root.addEventListener('click', (e) => { const b = e.target.closest('[data-block]'); if (!b) return; const tag = b.dataset.block; closePopover(); LNEditor.exec('formatBlock', '<' + tag + '>'); });
    }, 190);
  }
  function handleToolbarAction(action) {
    if (!LNEditor || !state.note) return;
    const s = LNEditor.getToolbarState();
    switch (action) {
      case 'undo': LNEditor.undo(); break;
      case 'redo': LNEditor.redo(); break;
      case 'bold': LNEditor.exec('bold'); break;
      case 'italic': LNEditor.exec('italic'); break;
      case 'underline': LNEditor.exec('underline'); break;
      case 'strike': LNEditor.exec('strikeThrough'); break;
      case 'ul': LNEditor.exec('insertUnorderedList'); break;
      case 'ol': LNEditor.exec('insertOrderedList'); break;
      case 'clear': LNEditor.exec('removeFormat'); break;
      case 'table': LNEditor.captureRange(); openTableDialog(); break;
      case 'row': LNEditor.insertImageRow(); break;
      case 'textset': LNEditor.captureRange(); openTextSetDialog('new'); break;
      case 'find-in-note': LNEditor.openFind(); break;
      case 'export-current': { const exportId = state.note.id; saveNow().then((ok) => { if (ok) openExportModal(exportId); }); break; }
      case 'inline-image': LNEditor.pickInlineImage(); break;
      case 'save': saveNow({ force: true }).then((ok) => { if (ok) toast('已保存', 'success', 1500); }); break;
      case 'zoom-in': applyZoom(state.config.zoom + 0.1); break;
      case 'zoom-out': applyZoom(state.config.zoom - 0.1); break;
      case 'zoom-reset': applyZoom(1); break;
      case 'row-add': { const row = state.rows.get(LNEditor.activeRowId); if (row) LNEditor.pickImagesForRow(row); break; }
      case 'row-rotate-left': LNEditor.rotateSelected(-90); break;
      case 'row-rotate-right': LNEditor.rotateSelected(90); break;
      case 'row-layer-up': LNEditor.moveLayer(1); break;
      case 'row-layer-down': LNEditor.moveLayer(-1); break;
      case 'row-delete': LNEditor.deleteSelectedItem(); break;
      case 'row-undo': LNEditor.undoRow(); break;
      case 'row-redo': LNEditor.redoRow(); break;
      case 'row-done': LNEditor.exitRowEdit(); break;
    }
  }
  function applyZoom(value) {
    const z = Math.round(clamp(value, 0.6, 2.0) * 100) / 100; state.config.zoom = z;
    const view = $('#editorView'); if (view) view.style.setProperty('--zoom', z);
    applyPageWidthVar(); LNEditor.fitRowsSoon(); renderEditorToolbar(); saveUiState();
  }
  function effectivePageWidth() {
    const zoom = Number(state.config.zoom) || 1;
    const sc = $('#paperScroll'); const viewport = (sc && sc.clientWidth > 0) ? sc.clientWidth : Math.max(0, window.innerWidth - 10);
    const avail = Math.max(360, Math.floor((viewport - 36) / zoom));
    return Math.max(320, Math.min(Number(state.config.page_width) || 960, avail));
  }
  function applyPageWidthVar() {
    const view = $('#editorView'); if (view) view.style.setProperty('--pw', effectivePageWidth() + 'px');
  }
  function applyPageWidth(width) {
    const w = clamp(Math.round(width || 960), 560, 1200); state.config.page_width = w;
    applyPageWidthVar(); LNEditor.fitRowsSoon(); saveUiState();
  }

  /* -------------------------------- Editor init ------------------------------ */
  function initEditorInteractions() {
    LNEditor.init(app);
    const tb = $('#editorToolbar');
    tb.addEventListener('mousedown', (e) => { if (e.target.closest('button')) e.preventDefault(); });
    tb.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action]'); if (!btn) return;
      const action = btn.dataset.action;
      if (action === 'color') { openColorPopover(btn); return; }
      if (action === 'block') { openBlockPopover(btn); return; }
      handleToolbarAction(action);
    });
    const scroller = $('#paperScroll');
    scroller.addEventListener('wheel', (e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); applyZoom(state.config.zoom + (e.deltaY < 0 ? 0.1 : -0.1)); } }, { passive: false });
    $('#noteTitle').addEventListener('focus', () => {});
    renderEditorToolbar();
  }
  app.onFindToggle = function (open) { state.findOpen = !!open; renderRail(); };

  /* ---------------------------- Global interactions -------------------------- */
  function handleActionClick(btn, e) {
    const action = btn.dataset.action; if (!action) return;
    switch (action) {
      case 'new-note': newNote(btn.dataset.folderId !== undefined ? Number(btn.dataset.folderId) : undefined); break;
      case 'new-root-folder': promptNewFolder(null); break;
      case 'new-subfolder': promptNewFolder(state.libraryFolder); break;
      case 'batch-export': openBatchExportModal(); break;
      case 'clear-search': state.searchDraft = ''; state.searchResults = null; state.searchPending = false; state.searchSeq++; const inp = $('#globalSearchInput'); if (inp) { inp.value = ''; inp.focus(); const wrap = inp.closest('.global-search'); const cb = wrap && wrap.querySelector('.search-clear'); if (cb) cb.remove(); } renderLibraryContent(); break;
      case 'folder-back': { const f = state.folders.find((x) => x.id === state.libraryFolder); showLibrary(f ? f.parent_id ?? null : null); break; }
      case 'open-home': showHome(); break;
    }
  }
  function initGlobalEvents() {
    // Tabs, top-bar actions and the library use event delegation so re-renders are cheap.
    $('#tabbar').addEventListener('click', (e) => {
      const close = e.target.closest('[data-close-tab]'); if (close) { e.stopPropagation(); closeTab(Number(close.dataset.closeTab)); return; }
      const topBtn = e.target.closest('[data-top-action]'); if (topBtn) { handleTopAction(topBtn.dataset.topAction); return; }
      if (e.target.closest('[data-home-tab]')) { showHome(); return; }
      const tab = e.target.closest('[data-note-tab]'); if (tab) openNote(Number(tab.dataset.noteTab));
    });
    $('#tabbar').addEventListener('auxclick', (e) => { if (e.button !== 1) return; const tab = e.target.closest('[data-note-tab]'); if (tab) { e.preventDefault(); closeTab(Number(tab.dataset.noteTab)); } });
    $('#tabbar').addEventListener('contextmenu', (e) => {
      const tab = e.target.closest('[data-note-tab]'); if (!tab) return; e.preventDefault(); const id = Number(tab.dataset.noteTab);
      app.openContextMenu(e.clientX, e.clientY, [
        { label: '关闭标签', icon: 'close', shortcut: 'Ctrl W', action: () => closeTab(id) },
        { label: '关闭其他标签', icon: 'close', action: () => closeOtherTabs(id) },
        { sep: true },
        { label: '记录/查看编辑时间…', icon: 'clock', action: () => openEditRecordDialog(id) },
        { label: '导出这篇笔记…', icon: 'export', action: () => openExportModal(id) },
        { sep: true },
        { label: '删除笔记', icon: 'trash', danger: true, action: () => deleteNoteById(id) },
      ]);
    });
    const lib = $('#libraryView');
    lib.addEventListener('click', (e) => {
      const actionEl = e.target.closest('[data-action]'); if (actionEl) { handleActionClick(actionEl, e); return; }
      const toggle = e.target.closest('[data-tree-toggle]'); if (toggle) { e.stopPropagation(); const id = Number(toggle.dataset.treeToggle); if (state.expandedFolders.has(id)) state.expandedFolders.delete(id); else state.expandedFolders.add(id); renderLibrary(); return; }
      const tree = e.target.closest('[data-tree-folder]'); if (tree) { const v = tree.dataset.treeFolder; showLibrary(v === 'root' ? null : Number(v)); return; }
      const crumb = e.target.closest('[data-crumb-folder]'); if (crumb) { showLibrary(Number(crumb.dataset.crumbFolder)); return; }
      const folder = e.target.closest('[data-folder-card]'); if (folder) { showLibrary(Number(folder.dataset.folderCard)); return; }
      const note = e.target.closest('[data-note-card]'); if (note) { openNote(Number(note.dataset.noteCard)); return; }
    });
    lib.addEventListener('input', (e) => { if (e.target && e.target.id === 'globalSearchInput') onSearchInput(e.target.value); });
    lib.addEventListener('contextmenu', (e) => {
      const note = e.target.closest('[data-note-card]'); const folder = e.target.closest('[data-folder-card]'); const tree = e.target.closest('.tree-row[draggable="true"]');
      if (note) { e.preventDefault(); app.openContextMenu(e.clientX, e.clientY, openNoteMenu(Number(note.dataset.noteCard)) || []); }
      else if (folder) { e.preventDefault(); app.openContextMenu(e.clientX, e.clientY, openFolderMenu(Number(folder.dataset.folderCard)) || []); }
      else if (tree) { const id = Number(tree.dataset.treeFolder); if (id) { e.preventDefault(); app.openContextMenu(e.clientX, e.clientY, openFolderMenu(id) || []); } }
    });
    setupLibraryDnD();
    // Document-wide action dispatcher (editor toolbar is handled separately; this covers library buttons only).
    // Settings/actions inside editor toolbar should not bubble to it because they are buttons with data-action; the toolbar handler handles them and stops propagation below.
    $('#editorToolbar').addEventListener('click', (e) => { if (e.target.closest('[data-action]')) e.stopPropagation(); });
    document.addEventListener('click', (e) => { const btn = e.target.closest && e.target.closest('[data-action]'); if (!btn || btn.closest('#editorToolbar') || btn.closest('#libraryView') || btn.closest('#tabbar')) return; handleActionClick(btn, e); });
    document.addEventListener('pointerdown', (e) => {
      if (!e.target.closest || !e.target.closest('.context-menu')) closeContextMenu();
      if (!e.target.closest || !e.target.closest('.popover')) { const anchorAction = e.target.closest && e.target.closest('[data-action="color"],[data-action="block"]'); if (!anchorAction) closePopover(); }
    }, true);
    document.addEventListener('keydown', onGlobalKeyDown);
    document.addEventListener('paste', (e) => {}, false);
    // Prevent stray file drops over the app chrome from navigating the WebView.
    document.addEventListener('dragover', (e) => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) { if (!e.target.closest || !e.target.closest('#richEditor')) e.preventDefault(); } });
    document.addEventListener('drop', (e) => { if (e.target.closest && e.target.closest('#richEditor')) return; if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) e.preventDefault(); });
    window.addEventListener('blur', () => {});
  }
  function onGlobalKeyDown(e) {
    const key = e.key; const lower = (key || '').toLowerCase(); const mod = e.ctrlKey || e.metaKey; const target = e.target; const inRich = target && target.closest && target.closest('#richEditor'); const inInput = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable); const inFormField = target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || (target.isContentEditable && !inRich));
    if (key === 'Escape') {
      if ($('#contextRoot').children.length) { closeContextMenu(); e.preventDefault(); return; }
      if ($('#popoverRoot').children.length) { closePopover(); e.preventDefault(); return; }
      if (state.lightboxOpen) { closeLightbox(); e.preventDefault(); return; }
      if (state.modal) { closeModal(); e.preventDefault(); return; }
      if (state.findOpen) { LNEditor.closeFind(); e.preventDefault(); return; }
      return;
    }
    if (key === 'F1') { e.preventDefault(); openShortcutsModal(); return; }
    if (state.modal) return;
    if (state.lightboxOpen) return;
    if (mod && !e.altKey) {
      if (lower === 's') { e.preventDefault(); saveNow({ force: true }).then((ok) => { if (ok) toast('已保存', 'success', 1500); }); return; }
      if (lower === 'n' && !e.shiftKey) { e.preventDefault(); newNote(); return; }
      if (lower === 'w' && !e.shiftKey) { e.preventDefault(); if (state.activeView === 'editor' && state.activeNoteId != null) closeTab(state.activeNoteId); return; }
      if (key === 'Tab') { e.preventDefault(); cycleTab(e.shiftKey ? -1 : 1); return; }
      if (/^[1-9]$/.test(key) && !e.shiftKey) { e.preventDefault(); selectTabByIndex(Number(key) - 1); return; }
      if (lower === 'f' && !e.shiftKey && !e.altKey) { e.preventDefault(); if (state.activeView === 'editor') LNEditor.openFind(); else focusGlobalSearch(); return; }
      if (lower === 'k') { if (e.shiftKey) { if (state.activeView === 'editor' && !inFormField) { e.preventDefault(); LNEditor.captureRange(); openTextSetDialog('new'); } } else { if (!inRich) { e.preventDefault(); if (state.activeView === 'editor') { toast('Ctrl+K 可在文件页搜索全部笔记；当前请用 Ctrl+F 查找本文', 'info', 2200); } else focusGlobalSearch(); } } return; }
      if (lower === 'i' && e.shiftKey) { if (state.activeView === 'editor' && !inFormField) { e.preventDefault(); LNEditor.insertImageRow(); } return; }
      if (lower === 't' && state.activeView === 'editor' && !inFormField) { e.preventDefault(); LNEditor.captureRange(); openTableDialog(); return; }
      if (key === '=' || key === '+' || key === 'Add') { if (state.activeView === 'editor') { e.preventDefault(); applyZoom(state.config.zoom + 0.1); } return; }
      if (key === '-' || key === '_' || key === 'Subtract') { if (state.activeView === 'editor') { e.preventDefault(); applyZoom(state.config.zoom - 0.1); } return; }
      if (key === '0' && state.activeView === 'editor') { e.preventDefault(); applyZoom(1); return; }
      if (lower === 'b' || lower === 'i' || lower === 'u') { if (!inRich) return; return; } // handled by LNEditor.onKeyDown; document handler is a later bubble
    }
    if (state.activeView === 'editor' && !inRich && !inInput && state.note) {
      if (key === 'ArrowDown' || key === 'Enter') { /* let user click into paper; no auto steal */ }
    }
  }

  /* ------------------------------- Boot / close ------------------------------ */
  async function handleUntouchedOnExit() {
    for (const id of state.openTabs.filter((t) => state.untouchedNew.has(t))) {
      const choice = await askNewNoteSave(id);
      if (choice === 'cancel') return false;
      if (choice === 'discard') { if (!(await discardUntouchedNote(id))) return false; }
      else state.untouchedNew.delete(id);
    }
    updateTabSaveDot();
    return true;
  }
  window.__lnDesktopClose = async function () {
    try {
      if (!(await handleUntouchedOnExit())) { try { await api('cancel_close'); } catch (e) {} return; }
      if (state.activeView === 'editor' && state.note) { if (LNEditor.activeRowId) LNEditor.exitRowEdit(); await saveNow({ force: true }); }
      state.config.open_tabs = state.openTabs.slice(); state.config.active_note_id = state.activeView === 'editor' ? state.activeNoteId : null;
      await api('save_ui', { zoom: state.config.zoom, page_width: state.config.page_width, fit_width: state.config.fit_width, restore_tabs: state.config.restore_tabs, open_tabs: state.openTabs.slice(), active_note_id: state.config.active_note_id }).catch(() => {});
    } catch (e) {}
    try { await api('request_close'); } catch (e) {}
  };
  app.openExternal = function (href) { if (!href) return; api('open_url', { url: href }).catch((e) => toast(e.message || '无法打开链接', 'error')); };

  async function boot() {
    hydrateIcons();
    try {
      const data = await api('bootstrap');
      state.appVersion = data.app_version || state.appVersion; state.dataDir = data.data_dir; state.configDir = data.config_dir;
      state.folders = data.folders || []; state.notes = data.notes || []; state.stats = data.stats || {};
      state.config = Object.assign({ zoom: 1, page_width: 960, fit_width: false, open_tabs: [], active_note_id: null, restore_tabs: true }, data.config || {});
      state.config.zoom = clamp(Number(state.config.zoom) || 1, 0.6, 2.0); state.config.page_width = clamp(Number(state.config.page_width) || 960, 560, 1200);
      state.openTabs = []; state.libraryFolder = null;
      const validIds = new Set(state.notes.map((n) => n.id));
      if (state.config.restore_tabs) state.openTabs = (state.config.open_tabs || []).filter((id) => validIds.has(id));
      state._seenFolders = false;
      for (const f of state.folders) if (f.folder_count > 0) state.expandedFolders.add(f.id);
      state._seenFolders = true;
      initEditorInteractions(); initGlobalEvents(); renderRail(); renderTabs();
      let resizeRaf = 0; window.addEventListener('resize', () => { if (resizeRaf) return; resizeRaf = requestAnimationFrame(() => { resizeRaf = 0; applyPageWidthVar(); if (LNEditor.rich) LNEditor.fitRowsSoon(); }); });
      $('#editorView').style.setProperty('--zoom', String(state.config.zoom)); applyPageWidthVar();
      const appEl = $('#app'); appEl.classList.remove('is-loading'); appEl.setAttribute('aria-hidden', 'false');
      const activeId = state.config.restore_tabs ? state.config.active_note_id : null;
      if (activeId != null && validIds.has(activeId)) { if (!state.openTabs.includes(activeId)) state.openTabs.push(activeId); await openNote(activeId); }
      else await showHome();
      renderEditorToolbar();
      const bootScreen = $('#bootScreen'); bootScreen.classList.add('is-done'); setTimeout(() => bootScreen.remove(), 450);
      document.documentElement.dataset.ready = '1';
    } catch (e) {
      const screen = $('#bootScreen'); if (screen) { screen.innerHTML = `<img class="boot-planet" src="/assets/logo.svg" alt=""><div class="boot-word">木星书房</div><div class="boot-sub" style="max-width:520px;text-align:center;line-height:1.9;letter-spacing:.02em">启动遇到问题<br>${esc(e.message || e)}</div>`; }
      console.error(e);
    }
  }
  window.addEventListener('DOMContentLoaded', boot);
  // expose small helpers for diagnostics / automated UI checks
  app._test = { state, api, openNote, openExportModal, openSettingsModal, applyZoom, renderLibrary, runSearch: onSearchInput };
})();
