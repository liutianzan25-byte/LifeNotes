/* LifeNotes · editor.js
 * Rich-text surface, safe HTML compatibility layer, undo history, formatting,
 * tables, text-set chips, inline images, drag/paste and image-row editing.
 */
(function () {
  'use strict';
  const E = window.LNEditor = {};
  const SVG = (paths, vb = '0 0 24 24') => `<svg viewBox="${vb}" width="100%" height="100%" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${paths}</svg>`;
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const BLOCK_TAGS = new Set(['p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'blockquote', 'pre', 'hr']);
  const ALLOWED = new Set(['p', 'div', 'br', 'span', 'b', 'strong', 'i', 'em', 'u', 's', 'strike', 'del', 'sub', 'sup', 'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tfoot', 'tr', 'td', 'th', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'pre', 'code', 'a', 'hr']);
  const DROP = new Set(['script', 'style', 'iframe', 'object', 'embed', 'form', 'input', 'button', 'textarea', 'select', 'option', 'link', 'meta', 'svg', 'canvas', 'audio', 'video', 'noscript', 'template']);
  const STYLE_KEEP = new Set(['color', 'background-color', 'font-weight', 'font-style', 'font-size', 'text-decoration', 'text-decoration-line', 'text-align', 'vertical-align']);

  function harmonizeLegacyColor(value) {
    const v = String(value || '').trim().toLowerCase().replace(/\s+/g, '');
    if (['#1a73e8', 'rgb(26,115,232)', 'rgb(26, 115, 232)'].includes(v)) return '#3c6c80';
    if (['#d0021b', 'rgb(208,2,27)', 'rgb(208, 2, 27)'].includes(v)) return '#a64536';
    if (['#1e8e3e', 'rgb(30,142,62)', 'rgb(30, 142, 62)'].includes(v)) return '#55715b';
    if (['#000000', '#000', 'rgb(0,0,0)', 'rgb(0, 0, 0)'].includes(v)) return '#2f2118';
    if (['#ffffff', '#fff', 'rgb(255,255,255)', 'rgb(255, 255, 255)'].includes(v)) return '#fff7e8';
    return value;
  }

  function cleanStyle(raw, tag) {
    const out = [];
    for (const part of String(raw || '').split(';')) {
      const i = part.indexOf(':'); if (i < 0) continue;
      const prop = part.slice(0, i).trim().toLowerCase();
      let val = part.slice(i + 1).trim();
      if (!STYLE_KEEP.has(prop) || !val || val.length > 80) continue;
      if (/url\s*\(|expression\s*\(|javascript:|@import|behavior\s*:/i.test(val)) continue;
      if (prop === 'font-weight') {
        if (!/^(normal|bold|bolder|lighter|[1-9]00)$/i.test(val)) continue;
      } else if (prop === 'font-style') {
        if (!/^(normal|italic|oblique)$/i.test(val)) continue;
      } else if (prop === 'text-align') {
        if (!/^(left|right|center|justify|start|end)$/i.test(val)) continue;
      } else if (prop === 'vertical-align') {
        if (!/^(top|middle|bottom|baseline|sub|super)$/i.test(val)) continue;
      } else if (prop === 'font-size') {
        if (!/^\d+(\.\d+)?(px|pt|em|%)$/.test(val)) continue;
      } else if (prop === 'color' || prop === 'background-color') {
        if (!/^(#[0-9a-f]{3,8}|rgba?\([\d\s.,%]+\)|[a-zA-Z]+)$/.test(val)) continue;
        val = harmonizeLegacyColor(val);
        // The warm ink colour is the document default; leaving it implicit keeps
        // exported Markdown clean and avoids thousands of redundant spans.
        if (prop === 'color' && (val.toLowerCase() === '#2f2118' || val.toLowerCase() === 'rgb(47,33,24)' || val.toLowerCase() === 'rgb(47, 33, 24)')) continue;
      } else if (prop.startsWith('text-decoration')) {
        if (!/^(none|underline|line-through|overline|underline line-through|line-through underline)$/i.test(val)) continue;
      }
      out.push(`${prop}:${val}`);
    }
    return out.join(';');
  }

  function cleanImage(srcEl) {
    const src = (srcEl.getAttribute('src') || '').trim();
    const m = /^ln(img|row|set):\/\/([A-Za-z0-9_-]+)$/.exec(src);
    if (m) {
      const img = document.createElement('img');
      const kind = m[1], id = m[2];
      img.dataset['ln' + kind] = id;
      if (kind === 'img') { img.className = 'inline-img'; img.setAttribute('src', '/media/' + id); }
      else img.setAttribute('src', src);
      for (const a of ['width', 'height']) {
        const v = parseInt(srcEl.getAttribute(a) || '', 10);
        if (Number.isFinite(v) && v > 0 && v < 20000) img.setAttribute(a, String(Math.round(v)));
      }
      const alt = (srcEl.getAttribute('alt') || '').slice(0, 120); if (alt) img.setAttribute('alt', alt);
      return img;
    }
    if (/^data:image\/(png|jpe?g|gif|webp|bmp);base64,[A-Za-z0-9+/=\s]+$/i.test(src) && src.length < 12 * 1024 * 1024) {
      const img = document.createElement('img'); img.className = 'inline-img'; img.src = src;
      for (const a of ['width', 'height']) { const v = parseInt(srcEl.getAttribute(a) || '', 10); if (Number.isFinite(v) && v > 0) img.setAttribute(a, String(Math.round(v))); }
      return img;
    }
    return null;
  }

  function cleanInto(node, out) {
    if (node.nodeType === 3) { out.appendChild(document.createTextNode(node.nodeValue)); return; }
    if (node.nodeType !== 1) return;
    const tag = node.tagName.toLowerCase();
    if (DROP.has(tag) || tag === 'head' || tag === 'body' || tag === 'html') return;
    if (tag === 'img') { const img = cleanImage(node); if (img) out.appendChild(img); return; }
    let outTag = tag;
    let extra = '';
    if (tag === 'b' || tag === 'strong') outTag = tag;
    else if (tag === 'i' || tag === 'em') outTag = tag;
    else if (tag === 'u' || tag === 'ins') outTag = 'u';
    else if (tag === 'strike' || tag === 'del' || tag === 's') outTag = 's';
    else if (tag === 'font') { outTag = 'span'; const c = node.getAttribute('color'); if (c && /^#[0-9a-f]{3,6}$/i.test(c)) extra = `color:${c}`; }
    if (outTag === 'img' || DROP.has(outTag)) return;
    if (!ALLOWED.has(outTag)) {
      for (const child of Array.from(node.childNodes)) cleanInto(child, out);
      return;
    }
    const el = document.createElement(outTag);
    if (outTag === 'a') {
      const href = (node.getAttribute('href') || '').trim();
      if (/^(https?:\/\/|mailto:)/i.test(href)) el.setAttribute('href', href);
    }
    if (outTag === 'td' || outTag === 'th') {
      for (const a of ['colspan', 'rowspan']) { const v = parseInt(node.getAttribute(a) || '', 10); if (Number.isFinite(v) && v > 0 && v <= 50) el.setAttribute(a, String(v)); }
    }
    const style = cleanStyle(node.getAttribute('style') || '', outTag);
    const merged = [style, extra].filter(Boolean).join(';');
    if (merged) el.setAttribute('style', merged);
    for (const child of Array.from(node.childNodes)) cleanInto(child, el);
    if (outTag === 'span' && !el.hasAttribute('style') && !el.hasAttribute('class')) {
      while (el.firstChild) out.appendChild(el.firstChild);
    } else {
      out.appendChild(el);
    }
  }

  function cleanFragment(html) {
    const parser = new DOMParser();
    const doc = parser.parseFromString(String(html || '') + '', 'text/html');
    const frag = document.createDocumentFragment();
    for (const child of Array.from(doc.body.childNodes)) cleanInto(child, frag);
    return frag;
  }

  E.sanitizeForExport = function (html) {
    const box = document.createElement('div');
    box.appendChild(cleanFragment(html));
    // Drop legacy trailing empty paragraphs for a tidy export.
    const kids = Array.from(box.childNodes);
    for (let i = kids.length - 1; i >= 0; i--) {
      const n = kids[i];
      if (n.nodeType === 3 && !n.nodeValue.trim()) { box.removeChild(n); continue; }
      if (n.nodeType === 1 && n.tagName.toLowerCase() === 'p' && !n.textContent.trim() && !n.querySelector('img,table,hr') && box.children.length > 1) { box.removeChild(n); continue; }
      break;
    }
    return box.innerHTML;
  };

  function isBlankP(p) { return p && p.tagName === 'P' && !p.textContent.trim() && !p.querySelector('img,table,hr,.ln-set-chip,.ln-row-shell'); }
  E.deriveSetTitle = function (plainRaw) {
    const plain = String(plainRaw || '').replace(/^#+\s*/, '').replace(/\s+/g, ' ').trim();
    const clean = plain.replace(/^#+\s*/, '');
    let cut = -1;
    for (let i = 0; i < clean.length && i <= 24; i++) {
      const c = clean[i];
      if ('。！？.!?：:｜|'.includes(c)) {
        if (c === ':' && /\d/.test(clean[i - 1] || '') && /\d/.test(clean[i + 1] || '')) continue;
        if (i >= 3) { cut = i; break; }
      }
    }
    if (cut < 0) for (let i = 6; i < clean.length && i <= 24; i++) { if ('，,；;'.includes(clean[i])) { cut = i; break; } }
    const title = (cut >= 3 ? clean.slice(0, cut).trim() : clean.slice(0, 18).trim()) || '文字集';
    let excerpt = plain;
    if (plain.startsWith(title)) excerpt = plain.slice(title.length).replace(/^[\s，,：:｜|]+/, '').trim();
    return { title, excerpt: excerpt || plain };
  };
  function makeChip(setEntry) {
    const plain = String(setEntry.plain || '').replace(/^#+\s*/, '').replace(/\s+/g, ' ').trim();
    let title = String(setEntry.title || '').trim(), excerpt = plain;
    if (!title) {
      const derived = E.deriveSetTitle(plain);
      title = derived.title; excerpt = derived.excerpt;
    }
    if (!excerpt) excerpt = plain;
    const chip = document.createElement('span');
    chip.className = 'ln-set-chip'; chip.contentEditable = 'false'; chip.dataset.setId = setEntry.id;
    chip.innerHTML = `<span class="set-spine"></span><span class="set-body"><span class="set-kicker"><span class="svg-icon">${SVG('<path d="M6 4h9l3 3v13H6z"/><path d="M9 10h6M9 13h6M9 16h4"/>', '0 0 24 24')}</span>LIFENOTES · 文字集</span><span class="set-title">${esc(title)}</span><span class="set-excerpt">${esc(excerpt || '双击展开阅读')}</span><span class="set-foot">${plain.length} 字 · 双击展开</span></span>`;
    return chip;
  }
  E.makeChip = makeChip;

  function topLevelBlock(node, rich) {
    let cur = node;
    while (cur && cur !== rich) {
      if (cur.parentNode === rich) return cur;
      cur = cur.parentNode;
    }
    return null;
  }
  function rangeInRich(range, rich) {
    if (!range) return false;
    const n = range.commonAncestorContainer;
    return n === rich || rich.contains(n);
  }
  function fileToBase64(file) {
    return file.arrayBuffer().then((buf) => window.LNExport.b64Bytes(new Uint8Array(buf)));
  }
  function imageDims(blob) {
    return new Promise((resolve) => {
      const url = URL.createObjectURL(blob); const img = new Image();
      img.onload = () => { resolve({ w: img.naturalWidth || 400, h: img.naturalHeight || 300 }); URL.revokeObjectURL(url); };
      img.onerror = () => { URL.revokeObjectURL(url); resolve({ w: 400, h: 300 }); };
      img.src = url;
    });
  }
  function placeCaretAtEnd(el) {
    el.focus();
    const range = document.createRange(); range.selectNodeContents(el); range.collapse(false);
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
  }

  /** Copy plain text. The temporary textarea keeps this reliable in WebView2,
   * preserves the page's selection and works from both Ctrl+C and our menu. */
  E.copyText = function (text) {
    text = String(text || ''); if (!text) return false;
    const sel = window.getSelection(); const saved = [];
    if (sel) { for (let i = 0; i < sel.rangeCount; i++) { try { saved.push(sel.getRangeAt(i).cloneRange()); } catch (e) {} } }
    const ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0;pointer-events:none';
    document.body.appendChild(ta);
    let ok = false;
    try { ta.focus({ preventScroll: true }); ta.select(); ta.setSelectionRange(0, text.length); ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    if (sel && saved.length && this.rich && this.rich.isConnected) {
      try { this.rich.focus({ preventScroll: true }); sel.removeAllRanges(); saved.forEach((r) => sel.addRange(r)); } catch (e) {}
    }
    if (!ok) {
      try { if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(text).catch(() => {}); ok = true; } } catch (e) {}
    }
    return ok;
  };
  E.copyCurrentSelection = function (fallbackText) {
    const sel = window.getSelection(); const fromSel = sel ? sel.toString() : '';
    const text = fromSel || fallbackText || this.menuSelectionText || '';
    if (!text) return false;
    const ok = this.copyText(text);
    if (ok && this.app && this.app.toast) this.app.toast('已复制为纯文本', 'success', 1300);
    return ok;
  };
  E.cutCurrentSelection = function () {
    const sel = window.getSelection(); const fromSel = sel ? sel.toString() : '';
    const text = fromSel || this.menuSelectionText || '';
    if (!text) return;
    if (!this.copyText(text)) return;
    const r = this.savedRange;
    if (r && r.startContainer && r.startContainer.isConnected && rangeInRich(r, this.rich)) {
      this.rich.focus({ preventScroll: true }); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r.cloneRange()); document.execCommand('delete'); this.onInput();
    }
    if (this.app && this.app.toast) this.app.toast('已剪切为纯文本', 'success', 1300);
  };
  /** Insert incoming clipboard text as plain black body copy: no web fonts,
   * colours, headings, lists, links or images from the source are kept. */
  E.insertPlainText = function (text) {
    if (this.activeRowId || !text) return;
    const normalized = String(text).replace(/\r\n?/g, '\n');
    const sel = window.getSelection();
    let range = null;
    if (sel && sel.rangeCount && rangeInRich(sel.getRangeAt(0), this.rich)) range = sel.getRangeAt(0).cloneRange();
    else if (this.savedRange && rangeInRich(this.savedRange, this.rich)) range = this.savedRange.cloneRange();
    if (!range) return;
    this.rich.focus({ preventScroll: true });
    range.deleteContents();
    const fragment = document.createDocumentFragment();
    const style = 'color:#2f2118;font-weight:400;font-style:normal;text-decoration:none;font-size:15.5px;background-color:transparent';
    let last = null;
    normalized.split('\n').forEach((line, i) => {
      if (i > 0) { const br = document.createElement('br'); fragment.appendChild(br); last = br; }
      const span = document.createElement('span'); span.className = 'plain-paste';
      span.style.cssText = style; span.textContent = line || '\u00a0';
      fragment.appendChild(span); last = span;
    });
    range.insertNode(fragment);
    if (last && sel) {
      const after = document.createRange(); after.setStartAfter(last); after.collapse(true);
      sel.removeAllRanges(); sel.addRange(after); this.savedRange = after.cloneRange();
    }
    this.onInput();
  };
  E.pasteFromClipboard = async function () {
    if (this.activeRowId) return;
    this.rich.focus({ preventScroll: true }); this.restoreRange();
    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const text = await navigator.clipboard.readText(); if (text) { this.rich.focus({ preventScroll: true }); this.restoreRange(); this.insertPlainText(text); return; }
      }
    } catch (e) {}
    try { if (document.execCommand('paste')) return; } catch (e) {}
    this.app.toast('无法读取剪贴板，请直接按 Ctrl+V 粘贴', 'info', 2400);
  };

  E.init = function (app) {
    this.app = app;
    this.rich = document.getElementById('richEditor');
    this.titleInput = document.getElementById('noteTitle');
    this.toolbar = document.getElementById('editorToolbar');
    this.findBar = document.getElementById('findBar');
    this.findInput = document.getElementById('findInput');
    this.findCount = document.getElementById('findCount');
    this.paperScroll = document.getElementById('paperScroll');
    this.activeRowId = null; this.selectedRowItem = -1;
    this.undoStack = []; this.redoStack = []; this.lastSnapshot = ''; this.editBurst = false; this.editBurstTimer = null;
    this.pendingColor = null; this.pendingColorRange = null;
    this.rowUndo = []; this.rowRedo = []; this.rowBeforeEdit = null;
    this.savedRange = null; this.findRanges = []; this.findIndex = -1;
    this.loading = false; this.selectedChipId = null; this.pendingRowPick = null; this.menuSelectionText = '';
    this.rowContext = this.makeRowContext();

    try { document.execCommand('styleWithCSS', false, true); document.execCommand('defaultParagraphSeparator', false, 'p'); } catch (e) {}

    this.rowFileInput = document.createElement('input');
    this.rowFileInput.type = 'file'; this.rowFileInput.accept = 'image/png,image/jpeg,image/gif,image/webp,image/bmp'; this.rowFileInput.multiple = true; this.rowFileInput.style.display = 'none';
    this.inlineFileInput = document.createElement('input');
    this.inlineFileInput.type = 'file'; this.inlineFileInput.accept = 'image/png,image/jpeg,image/gif,image/webp,image/bmp'; this.inlineFileInput.multiple = true; this.inlineFileInput.style.display = 'none';
    document.body.append(this.rowFileInput, this.inlineFileInput);
    this.rowFileInput.addEventListener('change', async () => {
      const files = Array.from(this.rowFileInput.files || []); this.rowFileInput.value = '';
      if (files.length && this.pendingRowPick) { const row = this.pendingRowPick; this.pendingRowPick = null; await this.addImagesToRow(row, files, null); }
    });
    this.inlineFileInput.addEventListener('change', async () => {
      const files = Array.from(this.inlineFileInput.files || []); this.inlineFileInput.value = '';
      if (files.length) await this.insertInlineFiles(files);
    });

    this.titleInput.addEventListener('input', () => { if (this.loading) return; this.app.onTitleChanged(this.titleInput.value); });
    this.titleInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); this.focusStart(); } });
    this.rich.addEventListener('input', () => this.onInput());
    this.rich.addEventListener('beforeinput', (e) => { if (this.activeRowId && e.inputType !== 'insertText') { /* canvas has its own editing */ } });
    this.rich.addEventListener('keydown', (e) => this.onKeyDown(e));
    this.rich.addEventListener('paste', (e) => this.onPaste(e));
    this.rich.addEventListener('copy', (e) => {
      const sel = window.getSelection();
      if (sel && sel.rangeCount && rangeInRich(sel.getRangeAt(0), this.rich)) {
        const text = sel.toString(); if (text) { e.preventDefault(); e.clipboardData.setData('text/plain', text); }
      }
    });
    this.rich.addEventListener('dragover', (e) => { if (this.activeRowId) return; if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; } });
    this.rich.addEventListener('drop', (e) => this.onDrop(e));
    this.rich.addEventListener('contextmenu', (e) => this.onRichContextMenu(e));
    this.rich.addEventListener('dblclick', (e) => {
      const chip = e.target.closest && e.target.closest('.ln-set-chip');
      if (chip) { e.preventDefault(); e.stopPropagation(); const id = chip.dataset.setId; this.app.editTextSet(id); return; }
      const row = e.target.closest && e.target.closest('.ln-row-shell');
      if (row) return;
      const img = e.target.closest && e.target.closest('img.inline-img');
      if (img) { e.preventDefault(); this.app.openLightbox(img.src, img.alt || '图片'); }
    });
    this.rich.addEventListener('click', (e) => {
      const chip = e.target.closest && e.target.closest('.ln-set-chip');
      if (chip) { this.rich.querySelectorAll('.ln-set-chip.is-selected').forEach((c) => c.classList.remove('is-selected')); chip.classList.add('is-selected'); this.selectedChipId = chip.dataset.setId; return; }
      this.selectedChipId = null; this.rich.querySelectorAll('.ln-set-chip.is-selected').forEach((c) => c.classList.remove('is-selected'));
      const a = e.target.closest && e.target.closest('a[href]');
      if (a && (e.ctrlKey || e.metaKey)) { e.preventDefault(); this.app.openExternal(a.getAttribute('href')); }
    });
    document.addEventListener('selectionchange', () => {
      if (this.loading || !this.app || !this.app.state.note) return;
      if (this.activeRowId) return;
      const sel = window.getSelection();
      if (this.pendingColorRange) {
        const same = sel.rangeCount && sel.isCollapsed && sel.getRangeAt(0).startContainer === this.pendingColorRange.startContainer && sel.getRangeAt(0).startOffset === this.pendingColorRange.startOffset;
        if (!same) { this.pendingColor = null; this.pendingColorRange = null; }
      }
      if (sel.rangeCount && rangeInRich(sel.getRangeAt(0), this.rich)) {
        if (!this.selRaf) this.selRaf = requestAnimationFrame(() => { this.selRaf = null; this.app.renderEditorToolbar(); });
      }
    });
    if (window.ResizeObserver) {
      this.rowResizeObserver = new ResizeObserver(() => { if (this.rich) window.LNImageRow.fitAll(this.rich); });
    }
    this.findInput.addEventListener('input', () => this.find(this.findInput.value));
    this.findInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); this.findNext(e.shiftKey ? -1 : 1); } if (e.key === 'Escape') { e.preventDefault(); this.closeFind(); } });
    document.getElementById('findPrev').addEventListener('click', () => this.findNext(-1));
    document.getElementById('findNext').addEventListener('click', () => this.findNext(1));
    document.getElementById('findClose').addEventListener('click', () => this.closeFind());
  };

  E.markLoaded = function () {
    this.loading = false;
    this.rowResizeObserver && this.rowResizeObserver.disconnect();
    this.rowResizeObserver && this.rowResizeObserver.observe(this.rich);
  };

  E.load = function (bundle) {
    this.loading = true;
    const note = bundle.note;
    this.app.state.rows = new Map((bundle.rows || []).map((r) => { const row = window.LNImageRow.normalize(r); row.id = r.id; row.note_id = note.id; return [row.id, row]; }));
    this.app.state.sets = new Map((bundle.sets || []).map((s) => [s.id, s]));
    this.activeRowId = null; this.selectedRowItem = -1; this.selectedChipId = null;
    this.rowUndo = []; this.rowRedo = []; this.rowBeforeEdit = null;
    this.undoStack = []; this.redoStack = []; this.editBurst = false; clearTimeout(this.editBurstTimer);
    this.pendingColor = null; this.pendingColorRange = null;
    this.titleInput.value = note.title || '';
    let html = this.sanitizeForExport(note.content_html || '');
    if (!html.trim()) html = '<p><br></p>';
    this.rich.innerHTML = html;
    // mark inline images explicitly for serialization
    this.rich.querySelectorAll('img').forEach((img) => {
      const src = img.getAttribute('src') || '';
      if (src.startsWith('/media/')) img.classList.add('inline-img');
    });
    this.transformSpecialBlocks();
    this.lastSnapshot = this.serialize();
    this.loading = false;
    this.closeFind();
    this.clearFindHighlights();
    this.fitRowsSoon();
    this.app.updatePaperMeta();
    this.app.renderEditorToolbar();
  };

  E.transformSpecialBlocks = function () {
    const rich = this.rich;
    rich.querySelectorAll('img[data-lnrow]').forEach((img) => {
      const id = img.dataset.lnrow;
      const row = this.app.state.rows.get(id);
      let rep;
      if (row) rep = window.LNImageRow.createShell(row, this.rowContext, false);
      else { rep = document.createElement('span'); rep.className = 'ln-missing'; rep.textContent = '图片行数据缺失'; }
      img.replaceWith(rep);
    });
    rich.querySelectorAll('img[data-lnset]').forEach((img) => {
      const id = img.dataset.lnset;
      const entry = this.app.state.sets.get(id);
      let rep;
      if (entry) rep = makeChip(entry);
      else { rep = document.createElement('span'); rep.className = 'ln-missing'; rep.textContent = '文字集数据缺失'; }
      img.replaceWith(rep);
    });
    rich.querySelectorAll('img.inline-img, img[data-lnimg]').forEach((img) => {
      img.classList.add('inline-img');
      if (!img.dataset.lnimg) { const m = /^\/media\/([A-Za-z0-9_-]+)$/.exec(img.getAttribute('src') || ''); if (m) img.dataset.lnimg = m[1]; }
      img.draggable = false;
    });
    this.markSpecialParagraphs();
  };

  E.markSpecialParagraphs = function () {
    this.rich.querySelectorAll('p').forEach((p) => {
      p.classList.remove('row-paragraph', 'chip-paragraph');
      let directText = '';
      for (const n of Array.from(p.childNodes)) if (n.nodeType === 3) directText += n.nodeValue;
      directText = directText.trim();
      const elems = Array.from(p.children).filter((c) => c.tagName !== 'BR');
      if (elems.length === 1 && elems[0].classList.contains('ln-row-shell') && !directText) p.classList.add('row-paragraph');
      else if (elems.length && elems.every((c) => c.classList.contains('ln-set-chip') || c.classList.contains('ln-missing')) && !directText) p.classList.add('chip-paragraph');
    });
  };

  E.fitRowsSoon = function () {
    if (this._fitRaf) cancelAnimationFrame(this._fitRaf);
    this._fitRaf = requestAnimationFrame(() => { this._fitRaf = null; window.LNImageRow.fitAll(this.rich); });
  };

  E.serialize = function () {
    const clone = this.rich.cloneNode(true);
    clone.querySelectorAll('.ln-set-chip').forEach((chip) => {
      const img = document.createElement('img'); const id = chip.dataset.setId || '';
      img.setAttribute('src', 'lnset://' + id); img.setAttribute('width', '158'); img.setAttribute('height', '96');
      chip.replaceWith(img);
    });
    clone.querySelectorAll('.ln-row-shell').forEach((shell) => {
      const id = shell.dataset.rowId || ''; const row = this.app.state.rows.get(id);
      const img = document.createElement('img'); img.setAttribute('src', 'lnrow://' + id);
      img.setAttribute('width', String(Math.round(row ? row.width : 820))); img.setAttribute('height', String(Math.round(row ? row.height : 240)));
      shell.replaceWith(img);
    });
    clone.querySelectorAll('img.inline-img, img[data-lnimg]').forEach((img) => {
      if (img.dataset.lnimg) img.setAttribute('src', 'lnimg://' + img.dataset.lnimg);
      img.removeAttribute('class'); img.removeAttribute('data-lnimg'); img.removeAttribute('data-lnrow'); img.removeAttribute('data-lnset');
    });
    clone.querySelectorAll('[contenteditable]').forEach((el) => el.removeAttribute('contenteditable'));
    clone.querySelectorAll('*').forEach((el) => {
      for (const attr of Array.from(el.attributes)) if (attr.name.startsWith('data-') || attr.name === 'draggable') el.removeAttribute(attr.name);
      if (el.hasAttribute('class')) el.classList.remove('row-paragraph', 'chip-paragraph', 'is-selected', 'is-editing', 'is-file-over', 'is-empty', 'plain-paste');
      if (el.hasAttribute('class') && !el.getAttribute('class').trim()) el.removeAttribute('class');
    });
    // Tidy trailing empty paragraphs while keeping at least one paragraph for an empty note.
    let nodes = Array.from(clone.childNodes);
    let meaningful = nodes.some((n) => (n.nodeType === 1 && (!isBlankP(n) || !['P'].includes(n.tagName))) || (n.nodeType === 3 && n.nodeValue.trim()));
    for (let i = nodes.length - 1; i >= 0; i--) {
      const n = nodes[i];
      if (n.nodeType === 3 && !n.nodeValue.trim()) { clone.removeChild(n); continue; }
      if (meaningful && isBlankP(n) && clone.querySelectorAll(':scope > p').length > 1) { clone.removeChild(n); continue; }
      break;
    }
    return clone.innerHTML.trim();
  };

  E.onInput = function () {
    if (this.loading || this.app.state.savingInternally) return;
    this.pendingColor = null; this.pendingColorRange = null;
    if (!this.editBurst) {
      this.undoStack.push(this.lastSnapshot); if (this.undoStack.length > 80) this.undoStack.shift();
      this.redoStack = []; this.editBurst = true;
    }
    clearTimeout(this.editBurstTimer);
    this.editBurstTimer = setTimeout(() => { this.editBurst = false; this.lastSnapshot = this.serialize(); }, 560);
    this.lastSnapshot = this.serialize();
    this.markSpecialParagraphs();
    if (this.findBar && !this.findBar.classList.contains('is-hidden') && this.findInput.value.trim()) this.find(this.findInput.value, true);
    this.app.onContentChanged('body');
    this.app.renderEditorToolbar();
  };

  E.flushBurst = function () {
    if (this.editBurstTimer) { clearTimeout(this.editBurstTimer); this.editBurstTimer = null; }
    this.editBurst = false;
  };
  E.checkpoint = function () {
    this.flushBurst();
    this.undoStack.push(this.serialize()); if (this.undoStack.length > 80) this.undoStack.shift();
    this.redoStack = [];
  };
  E.modify = function (fn) {
    this.checkpoint();
    fn();
    this.lastSnapshot = this.serialize();
    this.markSpecialParagraphs();
    this.app.onContentChanged('body');
    if (this.findBar && !this.findBar.classList.contains('is-hidden') && this.findInput.value.trim()) this.find(this.findInput.value, true);
    this.app.renderEditorToolbar();
  };

  E.undo = function () {
    if (this.activeRowId) return this.undoRow();
    this.flushBurst();
    if (!this.undoStack.length) return;
    const cur = this.serialize();
    const prev = this.undoStack.pop(); this.redoStack.push(cur);
    this.restoreHtml(prev);
    this.app.onContentChanged('body');
  };
  E.redo = function () {
    if (this.activeRowId) return this.redoRow();
    this.flushBurst();
    if (!this.redoStack.length) return;
    const cur = this.serialize();
    const next = this.redoStack.pop(); this.undoStack.push(cur);
    this.restoreHtml(next);
    this.app.onContentChanged('body');
  };
  E.restoreHtml = function (html) {
    const was = this.loading; this.loading = true;
    const scroll = this.paperScroll.scrollTop;
    this.rich.innerHTML = this.sanitizeForExport(html) || '<p><br></p>';
    this.rich.querySelectorAll('img').forEach((img) => { const src = img.getAttribute('src') || ''; if (src.startsWith('/media/')) img.classList.add('inline-img'); });
    this.transformSpecialBlocks();
    this.lastSnapshot = this.serialize();
    this.loading = was; this.fitRowsSoon();
    this.paperScroll.scrollTop = scroll;
    this.app.updatePaperMeta();
    this.app.renderEditorToolbar();
  };

  E.captureRange = function () {
    const sel = window.getSelection();
    if (sel && sel.rangeCount) {
      const r = sel.getRangeAt(0);
      if (rangeInRich(r, this.rich)) { this.savedRange = r.cloneRange(); return this.savedRange; }
    }
    return null;
  };
  E.restoreRange = function () {
    if (this.activeRowId) return false;
    const r = this.savedRange;
    if (r && r.startContainer && r.startContainer.isConnected && rangeInRich(r, this.rich)) {
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r.cloneRange()); return true;
    }
    this.focusEnd(); return false;
  };
  E.focusEnd = function () {
    this.rich.focus();
    const range = document.createRange(); range.selectNodeContents(this.rich); range.collapse(false);
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
  };
  E.focusStart = function () {
    this.rich.focus();
    const range = document.createRange(); range.selectNodeContents(this.rich); range.collapse(true);
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
  };

  E.exec = function (cmd, value) {
    if (this.activeRowId) return;
    if (cmd === 'undo') return this.undo();
    if (cmd === 'redo') return this.redo();
    this.rich.focus();
    try { document.execCommand('styleWithCSS', false, true); } catch (e) {}
    try { document.execCommand(cmd, false, value == null ? null : value); } catch (e) {}
    if (cmd === 'foreColor') {
      const sel = window.getSelection();
      if (sel && sel.rangeCount && sel.isCollapsed && rangeInRich(sel.getRangeAt(0), this.rich)) {
        this.pendingColor = String(value || '').trim() || null; this.pendingColorRange = sel.getRangeAt(0).cloneRange();
      } else { this.pendingColor = null; this.pendingColorRange = null; }
    }
    this.app.renderEditorToolbar();
  };

  E.getToolbarState = function () {
    if (this.activeRowId) {
      const row = this.app.state.rows.get(this.activeRowId);
      const idx = this.selectedRowItem;
      return { rowEditing: true, undo: this.rowUndo.length > 0, redo: this.rowRedo.length > 0, hasSelection: idx >= 0, canUp: idx >= 0 && row && idx < row.items.length - 1, canDown: idx > 0, canDelete: idx >= 0 };
    }
    let bold = false, italic = false, underline = false, strike = false, ul = false, ol = false, block = 'p', color = '#2f2118', inside = false;
    const sel = window.getSelection();
    if (sel && sel.rangeCount && rangeInRich(sel.getRangeAt(0), this.rich)) {
      inside = true;
      try { bold = document.queryCommandState('bold'); italic = document.queryCommandState('italic'); underline = document.queryCommandState('underline'); strike = document.queryCommandState('strikeThrough'); ul = document.queryCommandState('insertUnorderedList'); ol = document.queryCommandState('insertOrderedList'); } catch (e) {}
      try { block = String(document.queryCommandValue('formatBlock') || 'p').toLowerCase().replace(/[<>]/g, ''); if (!/^(p|div|h1|h2|h3|h4|blockquote)$/.test(block)) block = 'p'; } catch (e) {}
      const node = sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement);
      if (node && this.rich.contains(node)) {
        try { color = getComputedStyle(node).color || color; } catch (e) {}
      }
      if (this.pendingColor && this.pendingColorRange && sel.isCollapsed) {
        const r = sel.getRangeAt(0);
        if (r.startContainer === this.pendingColorRange.startContainer && r.startOffset === this.pendingColorRange.startOffset) color = this.pendingColor;
      }
    }
    return { rowEditing: false, bold, italic, underline, strike, ul, ol, block, color, inside, undo: this.undoStack.length > 0, redo: this.redoStack.length > 0 };
  };

  /* ------------------------------- Tables ------------------------------- */
  E.insertTable = function (rows, cols) {
    rows = Math.max(1, Math.min(20, rows | 0)); cols = Math.max(1, Math.min(12, cols | 0));
    this.restoreRange();
    const sel = window.getSelection(); let top = null;
    if (sel && sel.rangeCount) top = topLevelBlock(sel.getRangeAt(0).startContainer, this.rich);
    if (top && top.closest && top.closest('td,th')) { this.app.toast('光标位于表格中，不能嵌套插入表格', 'error'); return; }
    this.modify(() => {
      const table = document.createElement('table');
      let html = '<tbody>';
      for (let r = 0; r < rows; r++) { html += '<tr>'; for (let c = 0; c < cols; c++) html += '<td><p><br></p></td>'; html += '</tr>'; }
      html += '</tbody>'; table.innerHTML = html;
      this.insertBlockNearCaret(table, false);
      requestAnimationFrame(() => { const cell = table.querySelector('td'); if (cell) { const r = document.createRange(); r.selectNodeContents(cell); r.collapse(true); sel.removeAllRanges(); sel.addRange(r); } this.rich.focus(); });
    });
    this.app.toast(`已插入 ${rows} × ${cols} 表格`, 'success');
  };
  E.insertBlockNearCaret = function (node, replaceEmpty = true) {
    let sel = window.getSelection(); let top = null;
    if (sel && sel.rangeCount) top = topLevelBlock(sel.getRangeAt(0).startContainer, this.rich);
    if (top && top.parentNode === this.rich) {
      if (replaceEmpty && isBlankP(top)) { top.replaceWith(node); top = node; }
      else top.after(node);
    } else this.rich.appendChild(node);
    const topNode = top && top.parentNode === this.rich ? top : node;
    if (topNode === node && !node.nextElementSibling) {
      const p = document.createElement('p'); p.innerHTML = '<br>'; node.after(p);
    }
    this.markSpecialParagraphs();
  };
  E.insertTableOp = function (cell, op) {
    if (!cell || !this.rich.contains(cell)) return;
    const table = cell.closest('table'); if (!table) return;
    const row = cell.closest('tr'); const cellIndex = Array.from(row.children).indexOf(cell);
    this.modify(() => {
      if (op === 'row-after' || op === 'row-before') {
        const nr = document.createElement('tr');
        for (let i = 0; i < row.children.length; i++) nr.insertAdjacentHTML('beforeend', '<td><p><br></p></td>');
        if (op === 'row-after') row.after(nr); else row.before(nr);
      } else if (op === 'col-after' || op === 'col-before') {
        Array.from(table.querySelectorAll('tr')).forEach((tr) => {
          const ref = tr.children[cellIndex]; if (!ref) return;
          const td = document.createElement(ref.tagName === 'TH' ? 'th' : 'td'); td.innerHTML = '<p><br></p>';
          if (op === 'col-after') ref.after(td); else ref.before(td);
        });
      } else if (op === 'del-row') {
        if (table.querySelectorAll('tr').length <= 1) table.remove(); else row.remove();
      } else if (op === 'del-col') {
        if (row.children.length <= 1) table.remove(); else Array.from(table.querySelectorAll('tr')).forEach((tr) => { const ref = tr.children[cellIndex]; if (ref) ref.remove(); });
      } else if (op === 'del-table') table.remove();
    });
    if (table.isConnected) { const cellNow = table.querySelector('td'); if (cellNow) { const r = document.createRange(); r.selectNodeContents(cellNow); r.collapse(true); const s = window.getSelection(); s.removeAllRanges(); s.addRange(r); } }
  };

  /* ----------------------------- Text sets ----------------------------- */
  E.insertTextSet = function (setEntry) {
    this.app.state.sets.set(setEntry.id, setEntry);
    this.restoreRange();
    this.modify(() => {
      const chip = makeChip(setEntry);
      const sel = window.getSelection();
      if (sel && sel.rangeCount && rangeInRich(sel.getRangeAt(0), this.rich)) {
        const r = sel.getRangeAt(0);
        let top = topLevelBlock(r.startContainer, this.rich);
        if (top && top.closest && top.closest('td,th')) { r.deleteContents(); r.insertNode(chip); }
        else {
          const p = document.createElement('p'); p.className = 'chip-paragraph'; p.appendChild(chip);
          r.deleteContents();
          // put a zero-width anchor back in the original paragraph if it was a text paragraph
          if (top && top.tagName === 'P' && top.textContent.trim() && !top.querySelector('img,.ln-set-chip')) {
            const after = top.nextSibling;
            this.rich.insertBefore(p, after);
          } else if (top && top.parentNode === this.rich) {
            if (isBlankP(top)) top.replaceWith(p); else top.after(p);
          } else this.rich.appendChild(p);
          if (!p.nextElementSibling) { const np = document.createElement('p'); np.innerHTML = '<br>'; p.after(np); }
        }
      } else {
        const p = document.createElement('p'); p.className = 'chip-paragraph'; p.appendChild(chip); this.rich.appendChild(p);
        const np = document.createElement('p'); np.innerHTML = '<br>'; p.after(np);
      }
    });
    requestAnimationFrame(() => { this.focusEnd(); });
  };
  E.refreshTextSet = function (setEntry) {
    this.app.state.sets.set(setEntry.id, setEntry);
    const old = this.rich.querySelector(`.ln-set-chip[data-set-id="${setEntry.id}"]`);
    if (old) old.replaceWith(makeChip(setEntry));
    this.markSpecialParagraphs();
  };
  E.removeTextSetDom = function (id) {
    const chip = this.rich.querySelector(`.ln-set-chip[data-set-id="${id}"]`);
    if (!chip) return;
    const p = chip.closest('p');
    chip.remove();
    if (p && !p.textContent.trim() && !p.querySelector('img,.ln-set-chip,br')) {
      if (this.rich.children.length > 1) p.remove();
    }
    this.markSpecialParagraphs();
  };
  E.deleteTextSet = function (id, skipConfirm) {
    const entry = this.app.state.sets.get(id);
    this.app.confirmDialog({ title: '删除文字集', message: `要删除文字集${entry && entry.title ? '「' + entry.title + '」' : ''}吗？正文里的卡片会一起消失。`, confirmText: '删除', danger: true }).then(async (yes) => {
      if (!yes) return;
      try {
        await this.app.api('delete_text_set', { id });
        this.modify(() => { this.removeTextSetDom(id); this.app.state.sets.delete(id); });
        this.app.toast('文字集已删除', 'success');
      } catch (e) { this.app.toast(e.message, 'error'); }
    });
  };

  /* ---------------------------- Inline images --------------------------- */
  E.uploadImageBlob = async function (blob) {
    if (!/^image\/(png|jpeg|gif|webp|bmp)$/i.test(blob.type || '')) {
      if (/^image\//i.test(blob.type || '')) {
        // Convert browser-supported clipboard images (e.g. image/png already) — unsupported types become PNG.
        const bmp = await imageDims(blob);
        const canvas = document.createElement('canvas'); canvas.width = bmp.w; canvas.height = bmp.h;
        canvas.getContext('2d').drawImage(await createImageBitmap(blob), 0, 0);
        const conv = await new Promise((res) => canvas.toBlob(res, 'image/png'));
        if (conv) blob = conv;
      } else throw new Error('仅支持 PNG、JPEG、GIF、WebP、BMP 图片');
    }
    const dims = await imageDims(blob);
    const data = await fileToBase64(blob);
    const res = await this.app.api('add_image', { data_base64: data });
    return { id: res.id, mime: res.mime, w: dims.w, h: dims.h, blob };
  };
  E.insertInlineFiles = async function (files) {
    this.restoreRange();
    for (const file of files) {
      if (!/^image\//i.test(file.type || '')) continue;
      try {
        const up = await this.uploadImageBlob(file);
        this.restoreRange();
        this.insertInlineImage(up);
      } catch (e) { this.app.toast(e.message || '图片插入失败', 'error'); }
    }
    this.app.renderEditorToolbar();
  };
  E.insertInlineImage = function (up) {
    this.modify(() => {
      const sel = window.getSelection(); let range = sel && sel.rangeCount ? sel.getRangeAt(0) : null;
      if (!range || !rangeInRich(range, this.rich)) { this.focusEnd(); range = sel.getRangeAt(0); }
      const cell = range.startContainer.nodeType === 1 ? range.startContainer.closest('td,th') : range.startContainer.parentElement && range.startContainer.parentElement.closest('td,th');
      const maxW = cell ? Math.max(90, Math.min(360, cell.getBoundingClientRect().width - 28)) : 520;
      let w = Math.min(up.w, maxW), h = Math.round(up.h * w / Math.max(1, up.w));
      if (h > 1200) { h = 1200; w = Math.round(up.w * h / Math.max(1, up.h)); }
      const img = document.createElement('img'); img.className = 'inline-img'; img.dataset.lnimg = up.id; img.src = '/media/' + up.id; img.setAttribute('width', String(Math.round(w))); img.setAttribute('height', String(Math.round(h))); img.alt = '图片';
      range.deleteContents(); range.insertNode(img);
      const after = document.createTextNode('\u200b'); img.after(after);
      const r = document.createRange(); r.setStart(after, 1); r.collapse(true); sel.removeAllRanges(); sel.addRange(r);
    });
  };
  E.pickInlineImage = function () { if (this.activeRowId) return; this.captureRange(); this.inlineFileInput.click(); };

  /* -------------------------- Paste & drop images ----------------------- */
  function hasFilesEvent(e) { return e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files'); }
  function inTableCell(rich) { const sel = window.getSelection(); if (!sel.rangeCount) return false; const n = sel.getRangeAt(0).startContainer; const el = n.nodeType === 1 ? n : n.parentElement; return !!(el && el.closest && el.closest('td,th') && rich.contains(el)); }
  function clipboardHtmlToText(html) {
    const d = document.createElement('div'); d.innerHTML = String(html || '');
    d.querySelectorAll('style,script,head,title,noscript').forEach((el) => el.remove());
    d.querySelectorAll('br').forEach((b) => b.replaceWith('\n'));
    d.querySelectorAll('p,div,li,tr,h1,h2,h3,h4,h5,h6,blockquote,pre').forEach((el) => el.append('\n'));
    return (d.innerText || d.textContent || '').replace(/\u00a0/g, ' ').replace(/\r\n?/g, '\n').replace(/\n{3,}/g, '\n\n').replace(/^\n+|\n+$/g, '');
  }
  E.onPaste = function (e) {
    const cd = e.clipboardData; if (!cd) return;
    const files = [];
    for (const item of Array.from(cd.items || [])) { if (item.kind === 'file' && /^image\//.test(item.type)) { const f = item.getAsFile(); if (f) files.push(f); } }
    if (files.length) {
      e.preventDefault();
      if (this.activeRowId) { const row = this.app.state.rows.get(this.activeRowId); if (row) this.addImagesToRow(row, files, null); return; }
      if (inTableCell(this.rich)) { this.captureRange(); this.insertInlineFiles(files); } else this.insertImagesAsNewRow(files);
      return;
    }
    // Text is always pasted as plain black body copy. Rich formatting from
    // websites/office apps (fonts, colours, links, headings, images) is dropped.
    let text = cd.getData('text/plain');
    if (!text) { const html = cd.getData('text/html'); if (html) text = clipboardHtmlToText(html); }
    if (text) {
      e.preventDefault();
      if (this.activeRowId) return;
      const sel = window.getSelection(); if (!sel || !sel.rangeCount || !rangeInRich(sel.getRangeAt(0), this.rich)) this.restoreRange();
      this.insertPlainText(text);
    }
  };
  E.onDrop = async function (e) {
    if (this.activeRowId) return;
    if (!hasFilesEvent(e)) return;
    e.preventDefault(); e.stopPropagation();
    const files = Array.from(e.dataTransfer.files || []).filter((f) => /^image\//i.test(f.type || ''));
    if (!files.length) return;
    if (e.target.closest && e.target.closest('.ln-row-shell')) return;
    // Place caret where the drop happened when possible.
    try {
      let r = null;
      if (document.caretRangeFromPoint) r = document.caretRangeFromPoint(e.clientX, e.clientY);
      if (r && rangeInRich(r, this.rich)) { const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r); this.savedRange = r.cloneRange(); }
    } catch (err) {}
    if (inTableCell(this.rich)) { this.captureRange(); await this.insertInlineFiles(files); }
    else await this.insertImagesAsNewRow(files);
  };

  /* ------------------------------ Image rows ---------------------------- */
  E.createRowAndInsert = async function (files, options = {}) {
    const app = this.app; if (!app.state.note) return;
    let uploaded = [];
    if (files && files.length) {
      for (const f of files) { if (!/^image\//i.test(f.type || '')) continue; try { uploaded.push(await this.uploadImageBlob(f)); } catch (e) { app.toast(e.message || '图片读取失败', 'error'); } }
      if (!uploaded.length) return;
    }
    const noteId = app.state.note.id;
    const width = app.state.config.page_width || 820;
    let height = options.height || 260;
    if (uploaded.length === 1) height = Math.max(200, Math.min(440, Math.round(uploaded[0].h * 0.62 + 24)));
    try {
      if (!options.keepRange) this.captureRange();
      const res = await app.api('create_image_row', { note_id: noteId, width, height, background: '#FFFDF7' });
      const row = window.LNImageRow.normalize(res.row);
      row.id = res.id; row.note_id = noteId;
      if (uploaded.length) this.layoutNewItems(row, uploaded, options.position || null);
      await app.api('save_image_row', { id: row.id, note_id: noteId, data: window.LNImageRow.clone(row) });
      app.state.rows.set(row.id, row);
      this.restoreRange();
      this.modify(() => { this.insertRowNode(row, true); });
      this.beginRowEdit(row.id);
      app.onContentChanged('body');
      app.renderEditorToolbar();
    } catch (e) { app.toast(e.message || '无法创建图片行', 'error'); }
  };

  E.layoutNewItems = function (row, uploaded, position) {
    let cursorX = position ? Math.max(4, position.x - 60) : 16;
    let cursorY = position ? Math.max(4, position.y - 40) : 14;
    let accX = 16, accY = 14;
    for (let i = 0; i < uploaded.length; i++) {
      const up = uploaded[i];
      const maxW = Math.max(40, row.width * 0.46), maxH = Math.max(30, row.height - 24);
      let scale = Math.min(1, maxW / up.w, maxH / up.h);
      if (up.w < 80 && up.h < 80) scale = 1;
      let w = Math.round(up.w * scale), h = Math.round(up.h * scale);
      w = Math.min(w, row.width - 8); h = Math.min(h, row.height - 8);
      let x, y;
      if (position) { x = position.x - w / 2 + i * 14; y = position.y - h / 2 + i * 14; }
      else { if (i === 0) { x = cursorX; y = cursorY; } else { accX += Math.min(w + 8, row.width * 0.25); if (accX + w > row.width - 8) { accX = 16; accY += 22; } x = accX; y = accY; } }
      x = Math.max(2, Math.min(row.width - w - 2, x)); y = Math.max(2, Math.min(row.height - h - 2, y));
      row.items.push({ type: 'image', id: up.id, x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10, w, h, angle: 0 });
    }
  };

  E.insertRowNode = function (row, editing) {
    const shell = window.LNImageRow.createShell(row, this.rowContext, !!editing);
    const p = document.createElement('p'); p.className = 'row-paragraph'; p.appendChild(shell);
    this.insertBlockNearCaret(p, true);
    window.LNImageRow.fitShell(shell, row);
    this.markSpecialParagraphs();
    return shell;
  };

  E.insertImageRow = async function () { await this.createRowAndInsert([], { height: 240 }); };

  E.insertImagesAsNewRow = async function (files, options = {}) { await this.createRowAndInsert(files, { keepRange: !!options.keepRange }); };

  E.getShell = function (rowId) { return this.rich.querySelector(`.ln-row-shell[data-row-id="${rowId}"]`); };
  E.beginRowEdit = function (rowId) {
    const row = this.app.state.rows.get(rowId); if (!row) return;
    if (this.activeRowId && this.activeRowId !== rowId) this.exitRowEdit();
    this.activeRowId = rowId; this.selectedRowItem = -1; this.savedRange = null;
    this.rowUndo = []; this.rowRedo = []; this.rowBeforeEdit = window.LNImageRow.clone(row);
    this.rich.querySelectorAll('.ln-row-shell.is-editing').forEach((s) => { if (s.dataset.rowId !== rowId) window.LNImageRow.refreshShell(s, s._lnRow, this.rowContext, false); });
    const shell = this.getShell(rowId); if (shell) { window.LNImageRow.refreshShell(shell, row, this.rowContext, true); window.LNImageRow.fitShell(shell, row); }
    this.app.renderEditorToolbar();
    this.app.updatePaperMeta();
  };
  E.exitRowEdit = function () {
    if (!this.activeRowId) return;
    const id = this.activeRowId; const row = this.app.state.rows.get(id); const shell = this.getShell(id);
    if (shell && row) { window.LNImageRow.refreshShell(shell, row, this.rowContext, false); window.LNImageRow.fitShell(shell, row); }
    this.activeRowId = null; this.selectedRowItem = -1; this.rowUndo = []; this.rowRedo = []; this.rowBeforeEdit = null;
    this.app.renderEditorToolbar();
    this.app.updatePaperMeta();
  };
  E.pushRowUndo = function (row) { this.rowUndo.push(window.LNImageRow.clone(row)); if (this.rowUndo.length > 60) this.rowUndo.shift(); this.rowRedo = []; };
  E.undoRow = function () {
    if (!this.activeRowId || !this.rowUndo.length) return;
    const cur = this.app.state.rows.get(this.activeRowId);
    const prev = this.rowUndo.pop(); this.rowRedo.push(window.LNImageRow.clone(cur));
    prev.id = cur.id; prev.note_id = cur.note_id;
    this.replaceRow(prev);
  };
  E.redoRow = function () {
    if (!this.activeRowId || !this.rowRedo.length) return;
    const cur = this.app.state.rows.get(this.activeRowId);
    const next = this.rowRedo.pop(); this.rowUndo.push(window.LNImageRow.clone(cur));
    next.id = cur.id; next.note_id = cur.note_id;
    this.replaceRow(next);
  };
  E.replaceRow = function (row) {
    this.app.state.rows.set(row.id, row);
    this.selectedRowItem = Math.min(this.selectedRowItem, row.items.length - 1);
    if (this.selectedRowItem < 0) this.selectedRowItem = -1;
    const shell = this.getShell(row.id); if (shell) { window.LNImageRow.refreshShell(shell, row, this.rowContext, true); window.LNImageRow.fitShell(shell, row); }
    this.persistRow(row, true); this.app.onContentChanged('row');
    this.app.renderEditorToolbar();
  };
  E.persistRow = function (row, saveNote) {
    const app = this.app; const snapshot = window.LNImageRow.clone(row); snapshot.id = row.id; snapshot.note_id = row.note_id;
    const p = app.api('save_image_row', { id: row.id, note_id: row.note_id, data: snapshot }).catch((e) => app.toast(e.message || '保存图片行失败', 'error'));
    if (saveNote) app.onContentChanged('row');
    return p;
  };
  E.selectRowItem = function (idx, refresh) {
    this.selectedRowItem = idx;
    if (this.activeRowId) { const shell = this.getShell(this.activeRowId); if (shell) shell.querySelectorAll('.ln-item').forEach((el) => el.classList.toggle('is-selected', Number(el.dataset.itemIndex) === idx)); }
    this.app.renderEditorToolbar();
  };
  E.onRowLiveChange = function (row) { /* height drag / move in progress: update note dirty state without saving every pixel */ this.app.onContentChanged('row-live'); };
  E.onRowChanged = function (row, immediate) { if (immediate) this.persistRow(row, true); else this.app.onContentChanged('row'); this.app.renderEditorToolbar(); };

  E.rotateSelected = function (delta) {
    if (!this.activeRowId || this.selectedRowItem < 0) return;
    const row = this.app.state.rows.get(this.activeRowId); const it = row.items[this.selectedRowItem]; if (!it) return;
    this.pushRowUndo(row); it.angle = (((Number(it.angle) || 0) + delta) % 360 + 360) % 360;
    const el = this.getShell(row.id).querySelector(`.ln-item[data-item-index="${this.selectedRowItem}"]`); if (el) window.LNImageRow.applyItemGeometry(el, it);
    this.persistRow(row, true); this.app.onContentChanged('row');
  };
  E.moveLayer = function (delta) {
    if (!this.activeRowId || this.selectedRowItem < 0) return;
    const row = this.app.state.rows.get(this.activeRowId); const i = this.selectedRowItem, j = i + delta; if (j < 0 || j >= row.items.length) return;
    this.pushRowUndo(row); [row.items[i], row.items[j]] = [row.items[j], row.items[i]]; this.selectedRowItem = j;
    const shell = this.getShell(row.id); window.LNImageRow.refreshShell(shell, row, this.rowContext, true); window.LNImageRow.fitShell(shell, row);
    this.persistRow(row, true); this.app.onContentChanged('row'); this.app.renderEditorToolbar();
  };
  E.deleteSelectedItem = function () {
    if (!this.activeRowId || this.selectedRowItem < 0) return;
    const row = this.app.state.rows.get(this.activeRowId); if (!row.items[this.selectedRowItem]) return;
    this.pushRowUndo(row); row.items.splice(this.selectedRowItem, 1); this.selectedRowItem = -1;
    const shell = this.getShell(row.id); window.LNImageRow.refreshShell(shell, row, this.rowContext, true); window.LNImageRow.fitShell(shell, row);
    this.persistRow(row, true); this.app.onContentChanged('row'); this.app.renderEditorToolbar();
  };

  E.makeRowContext = function () {
    const self = this;
    return {
      get selectedRowItem() { return self.selectedRowItem; },
      pushRowUndo: (row) => self.pushRowUndo(row),
      onRowLiveChange: (row) => self.onRowLiveChange(row),
      onRowChanged: (row, immediate) => self.onRowChanged(row, immediate),
      selectRowItem: (idx, refresh) => self.selectRowItem(idx, refresh),
      previewRow: (row, idx) => self.previewRow(row, idx),
      openRowMenu: (x, y, row, idx, editing) => self.openRowMenu(x, y, row, idx, editing),
      addImagesToRow: (row, files, pos) => self.addImagesToRow(row, files, pos),
      addImages: async (row, files, pos) => { self.beginRowEdit(row.id); await self.addImagesToRow(self.app.state.rows.get(row.id) || row, files, pos); },
    };
  };

  E.addImagesToRow = async function (row, files, position) {
    if (!row) return;
    if (this.activeRowId !== row.id) this.beginRowEdit(row.id);
    const uploaded = [];
    for (const f of files) { if (!/^image\//i.test(f.type || '')) continue; try { uploaded.push(await this.uploadImageBlob(f)); } catch (e) { this.app.toast(e.message || '图片读取失败', 'error'); } }
    if (!uploaded.length) return;
    const current = this.app.state.rows.get(row.id); if (!current) return;
    this.pushRowUndo(current);
    this.layoutNewItems(current, uploaded, position || null);
    const shell = this.getShell(current.id);
    if (shell) { window.LNImageRow.refreshShell(shell, current, this.rowContext, true); window.LNImageRow.fitShell(shell, current); }
    await this.persistRow(current, true); this.app.onContentChanged('row'); this.app.renderEditorToolbar();
  };
  E.pickImagesForRow = function (row) {
    this.pendingRowPick = this.app.state.rows.get(row.id) || row;
    this.rowFileInput.click();
  };
  E.previewRow = async function (row, idx) {
    try {
      if (idx >= 0 && row.items[idx] && row.items[idx].type === 'image') this.app.openLightbox('/media/' + row.items[idx].id, '图片预览');
      else { const url = await window.LNExport.renderRowPng(row, new Map()); this.app.openLightbox(url, '图片行预览'); }
    } catch (e) { this.app.toast('无法预览这张图片', 'error'); }
  };
  E.editCaption = async function (row, idx) {
    const it = row.items[idx]; if (!it) return;
    const initial = it.caption && it.caption.text ? it.caption.text : '';
    const value = await this.app.captionDialog({ initial, isNew: !it.caption });
    if (value == null) return;
    const nextText = String(value).trim(); if (nextText === initial.trim()) return;
    this.pushRowUndo(row);
    if (nextText) { it.caption = Object.assign({}, it.caption || {}, { text: nextText }); }
    else delete it.caption;
    await this.persistRow(row, true); this.app.onContentChanged('row');
  };
  E.deleteRowById = async function (rowId, skipConfirm) {
    const row = this.app.state.rows.get(rowId); if (!row) return;
    if (!skipConfirm) {
      const ok = await this.app.confirmDialog({ title: '移除图片行', message: '从正文中移除这条图片行？图片素材仍保留在本地素材库，可在设置里清理未引用的数据。', confirmText: '移除图片行', danger: true });
      if (!ok) return;
    }
    const shell = this.getShell(rowId);
    if (this.activeRowId === rowId) { this.activeRowId = null; this.selectedRowItem = -1; this.rowUndo = []; this.rowRedo = []; }
    this.modify(() => {
      if (shell) { const p = shell.closest('p'); if (p && p.children.length === 1) p.remove(); else shell.remove(); }
      this.app.state.rows.delete(rowId);
    });
    try { await this.app.api('delete_image_row', { id: rowId }); } catch (e) { this.app.toast(e.message || '删除图片行失败', 'error'); }
    if (!this.rich.children.length || !this.rich.querySelector('p,div,table,img')) { this.rich.innerHTML = '<p><br></p>'; this.lastSnapshot = this.serialize(); }
    this.app.onContentChanged('body'); this.app.renderEditorToolbar();
  };

  E.openRowMenu = function (x, y, row, idx, editing) {
    const app = this.app; const self = this;
    const item = idx >= 0 ? row.items[idx] : null;
    const items = [];
    if (!editing) {
      items.push({ label: '编辑图片行', icon: 'edit', action: () => self.beginRowEdit(row.id) });
      items.push({ label: '添加图片…', icon: 'imagePlus', action: () => self.pickImagesForRow(row) });
      items.push({ label: '查看整行', icon: 'eye', action: () => self.previewRow(row, -1) });
      if (item) {
        items.push({ sep: true }, { label: '查看图片', icon: 'zoom', action: () => self.previewRow(row, idx) }, { label: '图片说明…', icon: 'caption', action: () => self.editCaption(row, idx) });
      }
      items.push({ sep: true }, { label: '移除图片行', icon: 'trash', danger: true, action: () => self.deleteRowById(row.id) });
    } else {
      if (item) self.selectRowItem(idx, true);
      items.push({ label: '添加图片…', icon: 'imagePlus', action: () => self.pickImagesForRow(row) });
      if (item) {
        items.push({ label: '图片说明…', icon: 'caption', action: () => self.editCaption(row, idx) });
        items.push({ sep: true }, { label: '逆时针旋转 90°', icon: 'rotateLeft', action: () => self.rotateSelected(-90) }, { label: '顺时针旋转 90°', icon: 'rotateRight', action: () => self.rotateSelected(90) });
        items.push({ label: '上移一层', icon: 'layerUp', disabled: idx >= row.items.length - 1, action: () => self.moveLayer(1) }, { label: '下移一层', icon: 'layerDown', disabled: idx <= 0, action: () => self.moveLayer(-1) });
        items.push({ sep: true }, { label: '删除所选图片', icon: 'trash', danger: true, action: () => self.deleteSelectedItem() });
      } else items.push({ label: '完成编辑', icon: 'check', action: () => self.exitRowEdit() });
      if (!item) items.push({ sep: true }, { label: '移除图片行', icon: 'trash', danger: true, action: () => self.deleteRowById(row.id) });
    }
    app.openContextMenu(x, y, items);
  };

  /* ---------------------------- Rich context ---------------------------- */
  E.onRichContextMenu = function (e) {
    if (e.target.closest && e.target.closest('.ln-row-shell')) return;
    e.preventDefault(); e.stopPropagation();
    const target = e.target;
    const chip = target.closest && target.closest('.ln-set-chip');
    if (chip) {
      const id = chip.dataset.setId;
      this.app.openContextMenu(e.clientX, e.clientY, [
        { label: '编辑文字集…', icon: 'edit', action: () => this.app.editTextSet(id) },
        { label: '删除文字集', icon: 'trash', danger: true, action: () => this.deleteTextSet(id) },
      ]);
      return;
    }
    const cell = target.closest && target.closest('td,th');
    if (cell) {
      const self = this;
      this.app.openContextMenu(e.clientX, e.clientY, [
        { label: '在上方插入行', icon: 'rowUp', action: () => self.insertTableOp(cell, 'row-before') },
        { label: '在下方插入行', icon: 'rowDown', action: () => self.insertTableOp(cell, 'row-after') },
        { label: '在左侧插入列', icon: 'colLeft', action: () => self.insertTableOp(cell, 'col-before') },
        { label: '在右侧插入列', icon: 'colRight', action: () => self.insertTableOp(cell, 'col-after') },
        { sep: true },
        { label: '删除当前行', icon: 'trash', action: () => self.insertTableOp(cell, 'del-row') },
        { label: '删除当前列', icon: 'trash', action: () => self.insertTableOp(cell, 'del-col') },
        { label: '删除整个表格', icon: 'trash', danger: true, action: () => self.insertTableOp(cell, 'del-table') },
      ]);
      return;
    }
    const img = target.closest && target.closest('img.inline-img');
    if (img) {
      const id = img.dataset.lnimg;
      this.app.openContextMenu(e.clientX, e.clientY, [
        { label: '查看大图', icon: 'zoom', action: () => this.app.openLightbox(img.src, '图片') },
        { sep: true },
        { label: '删除图片', icon: 'trash', danger: true, action: () => { this.modify(() => { img.remove(); this.ensureParagraphs(); }); } },
      ]);
      return;
    }
    const a = target.closest && target.closest('a[href]');
    if (a) {
      const href = a.getAttribute('href');
      this.app.openContextMenu(e.clientX, e.clientY, [
        { label: '打开链接', icon: 'external', action: () => this.app.openExternal(href) },
        { label: '移除链接', icon: 'unlink', action: () => { this.modify(() => { a.replaceWith(...a.childNodes); }); } },
      ]);
      return;
    }
    const self = this;
    this.captureRange();
    const selNow = window.getSelection(); this.menuSelectionText = selNow ? selNow.toString() : '';
    this.app.openContextMenu(e.clientX, e.clientY, [
      { label: '剪切', icon: 'scissors', shortcut: 'Ctrl X', action: () => self.cutCurrentSelection() },
      { label: '复制', icon: 'copy', shortcut: 'Ctrl C', action: () => self.copyCurrentSelection() },
      { label: '粘贴', icon: 'clipboard', shortcut: 'Ctrl V', action: () => self.pasteFromClipboard() },
      { sep: true },
      { label: '全选', icon: 'selectAll', shortcut: 'Ctrl A', action: () => self.exec('selectAll') },
    ]);
  };
  E.ensureParagraphs = function () {
    if (!this.rich.children.length) this.rich.innerHTML = '<p><br></p>';
    const last = this.rich.lastElementChild;
    if (last && (/^TABLE$/i.test(last.tagName) || last.classList.contains('row-paragraph'))) { const p = document.createElement('p'); p.innerHTML = '<br>'; this.rich.appendChild(p); }
  };

  /* ------------------------------ Keyboard ------------------------------ */
  E.onKeyDown = function (e) {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && !e.altKey) {
      const k = e.key.toLowerCase();
      if (k === 'z' && !e.shiftKey) { e.preventDefault(); this.undo(); return; }
      if ((k === 'y') || (k === 'z' && e.shiftKey)) { e.preventDefault(); this.redo(); return; }
      if (k === 'b') { e.preventDefault(); this.exec('bold'); return; }
      if (k === 'i') { e.preventDefault(); this.exec('italic'); return; }
      if (k === 'u') { e.preventDefault(); this.exec('underline'); return; }
      if (k === 'c' && !e.shiftKey) { const sel = window.getSelection(); const text = sel ? sel.toString() : ''; if (text) { e.preventDefault(); this.copyCurrentSelection(); } return; }
      if (k === 'x' && !e.shiftKey) { const sel = window.getSelection(); const text = sel ? sel.toString() : ''; if (text) { e.preventDefault(); this.menuSelectionText = text; this.captureRange(); this.cutCurrentSelection(); } return; }
    }
    if (e.key === 'Escape') {
      if (this.activeRowId) { e.preventDefault(); this.exitRowEdit(); return; }
      if (this.selectedChipId) { this.selectedChipId = null; this.rich.querySelectorAll('.ln-set-chip.is-selected').forEach((c) => c.classList.remove('is-selected')); e.preventDefault(); return; }
    }
    if (this.activeRowId && (e.key === 'Delete' || e.key === 'Backspace') && this.selectedRowItem >= 0) {
      e.preventDefault(); this.deleteSelectedItem();
    }
  };

  /* -------------------------------- Find -------------------------------- */
  E.openFind = function () {
    this.findBar.classList.remove('is-hidden');
    this.findInput.focus(); this.findInput.select();
    if (this.findInput.value.trim()) this.find(this.findInput.value); else this.findCount.textContent = '0 / 0';
    if (this.app && this.app.onFindToggle) this.app.onFindToggle(true);
  };
  E.closeFind = function () {
    if (!this.findBar) return;
   this.findBar.classList.add('is-hidden'); this.clearFindHighlights(); this.findRanges = []; this.findIndex = -1;
    if (this.app && this.app.onFindToggle) this.app.onFindToggle(false);
  };
  E.clearFindHighlights = function () {
    try { if (window.CSS && CSS.highlights) { CSS.highlights.delete('ln-find'); CSS.highlights.delete('ln-find-current'); } } catch (e) {}
  };
  E.find = function (query, keepIndex) {
    query = String(query || ''); this.clearFindHighlights(); this.findRanges = []; this.findIndex = -1;
    if (!query) { this.findCount.textContent = '0 / 0'; return; }
    const q = query.toLowerCase();
    const walker = document.createTreeWalker(this.rich, NodeFilter.SHOW_TEXT, { acceptNode: (n) => {
      const p = n.parentElement; if (!p || p.closest('.ln-row-shell,.ln-set-chip')) return NodeFilter.FILTER_REJECT;
      return n.nodeValue && n.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
    } });
    const nodes = []; let n;
    while ((n = walker.nextNode())) nodes.push(n);
    for (const node of nodes) {
      const text = node.nodeValue.toLowerCase(); let from = 0;
      while (true) {
        const pos = text.indexOf(q, from); if (pos < 0) break;
        const r = document.createRange(); r.setStart(node, pos); r.setEnd(node, pos + query.length); this.findRanges.push(r); from = pos + Math.max(1, query.length);
      }
    }
    if (!this.findRanges.length) { this.findCount.textContent = '0 / 0'; return; }
    this.findIndex = 0; this.applyFindHighlights();
  };
  E.applyFindHighlights = function () {
    if (!this.findRanges.length) { this.findCount.textContent = '0 / 0'; return; }
    this.findCount.textContent = `${this.findIndex + 1} / ${this.findRanges.length}`;
    try {
      if (window.CSS && CSS.highlights && window.Highlight) {
        CSS.highlights.set('ln-find', new Highlight(...this.findRanges));
        CSS.highlights.set('ln-find-current', new Highlight(this.findRanges[this.findIndex]));
      }
    } catch (e) {}
    const r = this.findRanges[this.findIndex]; if (!r) return;
    const el = r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement;
    if (el && el.scrollIntoView) el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' });
  };
  E.findNext = function (dir) {
    if (!this.findRanges.length) return;
    this.findIndex = (this.findIndex + dir + this.findRanges.length) % this.findRanges.length;
    this.applyFindHighlights();
  };
})();
