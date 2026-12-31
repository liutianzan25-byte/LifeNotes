/* LifeNotes · image rows
 * In-page collage canvas: drag, eight-handle resize, rotate, layer order,
 * captions, independent undo and the height-only-via-left-handle invariant.
 */
(function () {
  'use strict';
  const R = window.LNImageRow = {};
  const HANDLE_DIRS = ['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'];
  const MIN_ROW_H = 60, MAX_ROW_H = 1200;

  R.normalize = function (raw) {
    const row = raw && typeof raw === 'object' ? raw : { items: [] };
    row.width = Math.max(120, Number(row.width) || 820);
    row.height = Math.min(MAX_ROW_H, Math.max(MIN_ROW_H, Number(row.height) || 240));
    row.background = row.background || '#FFFDF7';
    if (!Array.isArray(row.items)) row.items = [];
    for (const it of row.items) {
      it.x = Number(it.x) || 0; it.y = Number(it.y) || 0;
      it.w = Math.max(8, Number(it.w) || 120); it.h = Math.max(8, Number(it.h) || 90);
      it.angle = Number(it.angle) || 0;
      if (!it.type) it.type = it.id ? 'image' : 'text';
    }
    return row;
  };

  R.clone = function (row) {
    return JSON.parse(JSON.stringify({ version: row.version || 3, width: row.width, height: row.height, background: row.background, items: row.items }));
  };

  R.hitTest = function (row, lx, ly) {
    for (let i = row.items.length - 1; i >= 0; i--) {
      const it = row.items[i];
      const cx = it.x + it.w / 2, cy = it.y + it.h / 2;
      const rad = -(Number(it.angle) || 0) * Math.PI / 180;
      const dx = lx - cx, dy = ly - cy;
      const rx = dx * Math.cos(rad) - dy * Math.sin(rad);
      const ry = dx * Math.sin(rad) + dy * Math.cos(rad);
      if (Math.abs(rx) <= it.w / 2 && Math.abs(ry) <= it.h / 2) return i;
    }
    return -1;
  };

  R.localPoint = function (shell, row, clientX, clientY) {
    const vp = shell.querySelector('.ln-row-viewport');
    const rect = vp.getBoundingClientRect();
    const scale = rect.width / row.width || 1;
    return { x: (clientX - rect.left) / scale, y: (clientY - rect.top) / scale, scale };
  };

  function applyItemGeometry(el, it) {
    el.style.left = it.x + 'px';
    el.style.top = it.y + 'px';
    el.style.width = it.w + 'px';
    el.style.height = it.h + 'px';
    el.style.transform = `rotate(${it.angle || 0}deg)`;
  }
  R.applyItemGeometry = applyItemGeometry;

  R.fitShell = function (shell, row) {
    if (!shell || !shell.isConnected) return;
    const width = shell.clientWidth;
    if (!width) return;
    const scale = width / row.width;
    shell.style.setProperty('--rw', row.width + 'px');
    shell.style.setProperty('--rh', row.height + 'px');
    shell.style.setProperty('--rs', String(scale));
    shell.style.setProperty('--row-bg', row.background || '#FFFDF7');
    shell.style.height = (row.height * scale) + 'px';
    const vp = shell.querySelector('.ln-row-viewport');
    if (vp) vp.style.background = row.background || '#FFFDF7';
  };

  R.fitAll = function (root) {
    if (!root) return;
    if (root.matches && root.matches('.ln-row-shell')) { if (root._lnRow) R.fitShell(root, root._lnRow); }
    root.querySelectorAll && root.querySelectorAll('.ln-row-shell').forEach((sh) => { if (sh._lnRow) R.fitShell(sh, sh._lnRow); });
  };

  R.createShell = function (row, ctx, editing) {
    const shell = document.createElement('span');
    shell.className = 'ln-row-shell' + (editing ? ' is-editing' : '');
    shell.dataset.rowId = row.id;
    shell.contentEditable = 'false';
    shell.setAttribute('aria-label', '图片行');
    R.refreshShell(shell, row, ctx, editing);
    return shell;
  };

  R.refreshShell = function (shell, row, ctx, editing) {
    row = R.normalize(row);
    const isEditing = editing == null ? shell.classList.contains('is-editing') : !!editing;
    shell.classList.toggle('is-editing', isEditing);
    shell._lnRow = row;
    shell.style.setProperty('--rw', row.width + 'px');
    shell.style.setProperty('--rh', row.height + 'px');
    shell.style.setProperty('--row-bg', row.background || '#FFFDF7');
    shell.innerHTML = '';
    shell.draggable = false;

    const heightHandle = document.createElement('span');
    heightHandle.className = 'row-height-handle';
    heightHandle.dataset.rowHandle = 'height';
    heightHandle.innerHTML = '<span class="svg-icon"><svg viewBox="0 0 24 24" width="10" height="10" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 15l6-6 6 6"/></svg></span><span class="grip"></span><span class="svg-icon"><svg viewBox="0 0 24 24" width="10" height="10" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span>';
    shell.appendChild(heightHandle);

    const vp = document.createElement('span');
    vp.className = 'ln-row-viewport' + (row.items.length ? '' : ' is-empty');
    const stage = document.createElement('span');
    stage.className = 'ln-row-stage';
    stage.style.setProperty('--rw', row.width + 'px');
    stage.style.setProperty('--rh', row.height + 'px');
    stage.style.background = row.background || '#FFFDF7';

    const grid = document.createElement('span');
    grid.className = 'ln-row-bg-grid';
    stage.appendChild(grid);

    row.items.forEach((it, index) => {
      const el = document.createElement('span');
      el.className = 'ln-item' + (it.type === 'text' ? ' text-item' : '') + (isEditing && ctx.selectedRowItem === index ? ' is-selected' : '');
      el.dataset.itemIndex = String(index);
      el.style.zIndex = String(index + 1);
      applyItemGeometry(el, it);
      if (it.type === 'image') {
        const img = document.createElement('img');
        img.src = '/media/' + encodeURIComponent(it.id || '');
        img.alt = '';
        img.draggable = false;
        img.addEventListener('error', () => {
          el.classList.add('is-missing');
          el.innerHTML = '<span style="display:flex;width:100%;height:100%;align-items:center;justify-content:center;background:#f5e8d5;color:#a07e62;font:11px sans-serif;border:1px dashed #d2b28c">图片缺失</span>';
        }, { once: true });
        el.appendChild(img);
      } else {
        const txt = document.createElement('span');
        txt.className = 'ln-text-item';
        try { txt.innerHTML = window.LNEditor ? window.LNEditor.sanitizeForExport(it.html || '') : (it.html || ''); }
        catch (e) { txt.textContent = String(it.html || '').replace(/<[^>]+>/g, ' '); }
        el.appendChild(txt);
      }
      if (isEditing) {
        for (const dir of HANDLE_DIRS) {
          const h = document.createElement('span');
          h.className = 'ln-handle';
          h.dataset.dir = dir;
          h.dataset.handleIndex = String(index);
          el.appendChild(h);
        }
      }
      stage.appendChild(el);
    });

    const emptyHint = document.createElement('span');
    emptyHint.className = 'ln-row-empty-hint';
    emptyHint.innerHTML = '<span class="svg-icon"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M4 17l5-5 4 3 3-2 4 4"/></svg></span><span>画布是空的 · 把图片拖进来，或点工具栏的「添加图片」</span>';
    const overlay = document.createElement('span');
    overlay.className = 'row-drop-overlay';
    overlay.innerHTML = '<span class="svg-icon"><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4m0 0L7 9m5-5l5 5"/><path d="M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3"/></svg></span><span>松开，把图片放进这一行</span>';
    vp.appendChild(stage);
    if (!row.items.length) vp.appendChild(emptyHint);
    vp.appendChild(overlay);
    shell.appendChild(vp);

    // --- display mode: double-click preview, right-click menu
    shell.ondblclick = (e) => {
      if (shell.classList.contains('is-editing')) return;
      e.preventDefault(); e.stopPropagation();
      const p = R.localPoint(shell, row, e.clientX, e.clientY);
      const idx = R.hitTest(row, p.x, p.y);
      ctx.previewRow(row, idx);
    };
    shell.oncontextmenu = (e) => {
      e.preventDefault(); e.stopPropagation();
      const p = R.localPoint(shell, row, e.clientX, e.clientY);
      const idx = R.hitTest(row, p.x, p.y);
      ctx.openRowMenu(e.clientX, e.clientY, row, idx, isEditing);
    };

    heightHandle.onpointerdown = (e) => {
      if (e.button !== 0) return;
      e.preventDefault(); e.stopPropagation();
      const rowRef = shell._lnRow;
      const startY = e.clientY, startH = rowRef.height;
      const scale = shell.clientWidth / rowRef.width || 1;
      const wasEditing = shell.classList.contains('is-editing');
      if (wasEditing && ctx.pushRowUndo) ctx.pushRowUndo(rowRef);
      heightHandle.classList.add('is-dragging');
      let moved = false;
      const onMove = (ev) => {
        const dy = (ev.clientY - startY) / scale;
        if (Math.abs(ev.clientY - startY) > 1) moved = true;
        rowRef.height = Math.round(Math.min(MAX_ROW_H, Math.max(MIN_ROW_H, startH + dy)));
        R.fitShell(shell, rowRef);
        if (ctx.onRowLiveChange) ctx.onRowLiveChange(rowRef);
      };
      const onUp = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        heightHandle.classList.remove('is-dragging');
        if (moved && ctx.onRowChanged) ctx.onRowChanged(rowRef, true);
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
    };

    if (isEditing) {
      vp.onpointerdown = (e) => {
        if (e.button !== 0) return;
        const handle = e.target.closest('.ln-handle');
        const itemEl = e.target.closest('.ln-item');
        if (handle && itemEl) {
          e.preventDefault(); e.stopPropagation();
          beginResize(e, row, Number(itemEl.dataset.itemIndex), handle.dataset.dir, shell, ctx);
        } else if (itemEl) {
          e.preventDefault(); e.stopPropagation();
          const idx = Number(itemEl.dataset.itemIndex);
          if (ctx.selectRowItem) ctx.selectRowItem(idx, false);
          beginMove(e, row, idx, shell, ctx);
        } else if (!e.target.closest('.row-height-handle')) {
          if (ctx.selectRowItem) ctx.selectRowItem(-1, true);
        }
      };
      vp.ondblclick = (e) => {
        e.preventDefault(); e.stopPropagation();
      };
    }

    // Dropping files onto a row enriches this row (regardless of current mode).
    shell.ondragover = (e) => {
      if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) {
        e.preventDefault(); e.stopPropagation();
        e.dataTransfer.dropEffect = 'copy';
        shell.classList.add('is-file-over');
      }
    };
    shell.ondragleave = (e) => { if (!shell.contains(e.relatedTarget)) shell.classList.remove('is-file-over'); };
    shell.ondrop = (e) => {
      const files = e.dataTransfer && e.dataTransfer.files ? Array.from(e.dataTransfer.files) : [];
      if (!files.length) return;
      e.preventDefault(); e.stopPropagation();
      shell.classList.remove('is-file-over');
      const p = R.localPoint(shell, row, e.clientX, e.clientY);
      if (ctx.addImagesToRow) ctx.addImagesToRow(row, files, { x: p.x, y: p.y });
    };
    if (shell.isConnected) R.fitShell(shell, row);
  };

  function beginMove(e, row, index, shell, ctx) {
    const it = row.items[index]; if (!it) return;
    const startX = e.clientX, startY = e.clientY, ox = it.x, oy = it.y;
    const scale = shell.clientWidth / row.width || 1;
    if (ctx.pushRowUndo) ctx.pushRowUndo(row);
    const el = shell.querySelector(`.ln-item[data-item-index="${index}"]`);
    let moved = false;
    const onMove = (ev) => {
      const dx = (ev.clientX - startX) / scale, dy = (ev.clientY - startY) / scale;
      if (Math.abs(ev.clientX - startX) + Math.abs(ev.clientY - startY) > 1) moved = true;
      it.x = Math.round((ox + dx) * 10) / 10; it.y = Math.round((oy + dy) * 10) / 10;
      if (el) applyItemGeometry(el, it);
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      if (moved && ctx.onRowChanged) ctx.onRowChanged(row, true);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }

  function beginResize(e, row, index, dir, shell, ctx) {
    const it = row.items[index]; if (!it) return;
    const startX = e.clientX, startY = e.clientY;
    const orig = { x: it.x, y: it.y, w: it.w, h: it.h, angle: it.angle || 0 };
    const scale = shell.clientWidth / row.width || 1;
    if (ctx.pushRowUndo) ctx.pushRowUndo(row);
    const el = shell.querySelector(`.ln-item[data-item-index="${index}"]`);
    let moved = false;
    const onMove = (ev) => {
      const dx = (ev.clientX - startX) / scale, dy = (ev.clientY - startY) / scale;
      if (Math.abs(dx) + Math.abs(dy) < 0.2) return;
      moved = true;
      const rad = -orig.angle * Math.PI / 180;
      const dxl = dx * Math.cos(rad) - dy * Math.sin(rad);
      const dyl = dx * Math.sin(rad) + dy * Math.cos(rad);
      const n = { ...it };
      if (dir.includes('e')) n.w = Math.max(12, orig.w + dxl);
      if (dir.includes('w')) { n.w = Math.max(12, orig.w - dxl); n.x = orig.x + orig.w - n.w; }
      if (dir.includes('s')) n.h = Math.max(12, orig.h + dyl);
      if (dir.includes('n')) { n.h = Math.max(12, orig.h - dyl); n.y = orig.y + orig.h - n.h; }
      Object.assign(it, n);
      if (el) applyItemGeometry(el, it);
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      if (moved && ctx.onRowChanged) ctx.onRowChanged(row, true);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  }
})();
