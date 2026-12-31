/* LifeNotes · exporters.js
 * HTML / Markdown / Word (.docx) generation in the renderer, where fonts,
 * canvas snapshots and rich-text structure are already available.
 */
(function () {
  'use strict';
  const X = window.LNExport = {};
  const enc = new TextEncoder();
  const b64 = (bytes) => {
    let s = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) s += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    return btoa(s);
  };
  X.b64Bytes = b64;
  const escapeHtml = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const escXml = escapeHtml;

  function mimeExt(mime) {
    if (!mime) return 'png';
    if (mime.includes('jpeg') || mime.includes('jpg')) return 'jpg';
    if (mime.includes('gif')) return 'gif';
    if (mime.includes('webp')) return 'webp';
    if (mime.includes('bmp')) return 'bmp';
    return 'png';
  }
  function extMime(ext) {
    ext = String(ext || 'png').toLowerCase();
    if (ext === 'jpg' || ext === 'jpeg') return 'image/jpeg';
    if (ext === 'gif') return 'image/gif';
    if (ext === 'webp') return 'image/webp';
    if (ext === 'bmp') return 'image/bmp';
    return 'image/png';
  }
  function dataUrlInfo(dataUrl) {
    const m = /^data:([^;,]+)?(?:;charset=[^;,]+)?;base64,(.*)$/s.exec(dataUrl || '');
    if (!m) return null;
    const mime = m[1] || 'application/octet-stream';
    const bin = atob(m[2]);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return { mime, bytes, ext: mimeExt(mime) };
  }
  function blobToBitmap(blob) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(blob);
      const img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = (e) => { URL.revokeObjectURL(url); reject(e); };
      img.src = url;
    });
  }
  async function getMedia(id, cache) {
    if (cache && cache.has(id)) return cache.get(id);
    const res = await fetch('/media/' + encodeURIComponent(id));
    if (!res.ok) throw new Error('图片数据不存在');
    const blob = await res.blob();
    const bytes = new Uint8Array(await blob.arrayBuffer());
    const item = { blob, bytes, mime: blob.type || 'image/png', dataUrl: `data:${blob.type || 'image/png'};base64,${b64(bytes)}` };
    if (cache) cache.set(id, item);
    return item;
  }

  function roundRect(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y); ctx.arcTo(x + w, y, x + w, y + h, rr); ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr); ctx.arcTo(x, y, x + w, y, rr); ctx.closePath();
  }
  function wrapLines(ctx, text, maxWidth, maxLines) {
    const lines = [];
    const paragraphs = String(text || '').replace(/\r/g, '').split('\n');
    for (const para of paragraphs) {
      if (lines.length >= maxLines) break;
      if (!para.trim()) { lines.push(''); continue; }
      let line = '';
      for (const ch of para) {
        if (ctx.measureText(line + ch).width > maxWidth && line) {
          lines.push(line);
          line = ch;
          if (lines.length >= maxLines) break;
        } else line += ch;
      }
      if (lines.length < maxLines) lines.push(line);
    }
    if (lines.length > maxLines) lines.length = maxLines;
    if (lines.length === maxLines && text && lines.join('').length < String(text).replace(/\s/g, '').length) {
      let last = lines[maxLines - 1];
      while (last.length && ctx.measureText(last + '…').width > maxWidth) last = last.slice(0, -1);
      lines[maxLines - 1] = last + '…';
    }
    return lines;
  }
  function innerTextOfHtml(html) {
    const d = document.createElement('div');
    d.innerHTML = String(html || '');
    d.querySelectorAll('style,script,head,title').forEach((el) => el.remove());
    return (d.innerText || d.textContent || '').replace(/\u00a0/g, ' ').replace(/\n{3,}/g, '\n\n').trim();
  }

  X.renderRowPng = async function (row, cache) {
    const W = Math.max(1, Math.round(Number(row.width) || 820));
    const H = Math.max(1, Math.round(Number(row.height) || 240));
    const scale = 2;
    const canvas = document.createElement('canvas');
    canvas.width = W * scale; canvas.height = H * scale;
    const ctx = canvas.getContext('2d');
    ctx.scale(scale, scale);
    ctx.fillStyle = row.background || '#FFFDF7';
    ctx.fillRect(0, 0, W, H);
    for (const it of (row.items || [])) {
      ctx.save();
      ctx.translate((Number(it.x) || 0) + (Number(it.w) || 0) / 2, (Number(it.y) || 0) + (Number(it.h) || 0) / 2);
      ctx.rotate((Number(it.angle) || 0) * Math.PI / 180);
      const w = Number(it.w) || 0, h = Number(it.h) || 0;
      try {
        if (it.type === 'image') {
          const med = await getMedia(it.id, cache);
          const img = await blobToBitmap(med.blob);
          ctx.drawImage(img, -w / 2, -h / 2, w, h);
        } else if (it.type === 'text') {
          const plain = innerTextOfHtml(it.html || '');
          const fs = Math.max(9, (Number(it.size) || 10) * 96 / 72);
          ctx.font = `${fs}px "Microsoft YaHei UI","Microsoft YaHei",sans-serif`;
          ctx.fillStyle = '#3c2a1f';
          ctx.textBaseline = 'top';
          const lines = wrapLines(ctx, plain, w, Math.max(1, Math.floor(h / (fs * 1.35))));
          lines.forEach((line, i) => ctx.fillText(line, -w / 2, -h / 2 + i * fs * 1.35));
        }
      } catch (e) { /* missing image: keep the blank slot */ }
      ctx.restore();
    }
    return canvas.toDataURL('image/png');
  };

  X.renderSetPng = function (setEntry) {
    const W = 158, H = 96, S = 2;
    const canvas = document.createElement('canvas');
    canvas.width = W * S; canvas.height = H * S;
    const c = canvas.getContext('2d');
    c.scale(S, S);
    const g = c.createLinearGradient(0, 0, W, H); g.addColorStop(0, '#fcf0dc'); g.addColorStop(1, '#f3dfc3');
    roundRect(c, 0.5, 0.5, W - 1, H - 1, 12); c.fillStyle = g; c.fill();
    c.strokeStyle = '#dcbf98'; c.lineWidth = 1; c.stroke();
    c.save(); roundRect(c, 0, 0, W, H, 12); c.clip();
    const sg = c.createLinearGradient(0, 0, 0, H); sg.addColorStop(0, '#b55a33'); sg.addColorStop(1, '#d6a15c');
    c.fillStyle = sg; c.fillRect(0, 0, 6, H);
    c.fillStyle = '#9b4a2e'; c.beginPath(); c.moveTo(0, H); c.lineTo(3, H - 14); c.lineTo(6, H); c.closePath(); c.fill();
    c.restore();
    const plain = String(setEntry.plain || innerTextOfHtml(setEntry.html || '')).replace(/\s+/g, ' ').trim();
    let title = String(setEntry.title || '').trim();
    let excerpt = plain;
    if (!title) {
      if (window.LNEditor && window.LNEditor.deriveSetTitle) { const d = window.LNEditor.deriveSetTitle(plain); title = d.title; excerpt = d.excerpt; }
      else { const cut = plain.indexOf('。'); const head = cut >= 0 && cut < 26 ? plain.slice(0, cut + 1) : plain.slice(0, 16); title = head || '文字集'; excerpt = plain.slice(head.length).trim(); }
    }
    c.fillStyle = '#a06a44'; c.font = '700 7.5px "Segoe UI",sans-serif'; c.fillText('L I F E N O T E S   ·   文 字 集', 16, 17);
    c.fillStyle = '#4c3020'; c.font = '700 12px "Microsoft YaHei UI","Microsoft YaHei",sans-serif'; c.textBaseline = 'top';
    const tl = wrapLines(c, title, 130, 1); c.fillText(tl[0] || '', 16, 26);
    c.fillStyle = '#80624d'; c.font = '10px "Microsoft YaHei UI","Microsoft YaHei",sans-serif';
    wrapLines(c, excerpt, 130, 2).forEach((l, i) => c.fillText(l, 16, 47 + i * 16));
    c.fillStyle = '#a58a71'; c.font = '8px "Microsoft YaHei UI",sans-serif'; c.fillText(`${plain.length} 字 · 双击展开`, 16, 81);
    return canvas.toDataURL('image/png');
  };

  /* Resolve lnimg / lnrow / lnset placeholders inside a sanitized DOM. */
  X.resolveImages = async function (root, bundle, cache) {
    const rows = new Map((bundle.rows || []).map((r) => [r.id, r]));
    const sets = new Map((bundle.sets || []).map((s) => [s.id, s]));
    for (const img of Array.from(root.querySelectorAll('img'))) {
      const src = img.getAttribute('src') || '';
      try {
        if (src.startsWith('lnimg://')) {
          const id = src.slice(8); const med = await getMedia(id, cache);
          img.setAttribute('src', med.dataUrl);
          if (!img.getAttribute('alt')) img.setAttribute('alt', '图片');
          if (!img.getAttribute('width') || !img.getAttribute('height')) {
            const bm = await blobToBitmap(med.blob);
            const mw = parseInt(img.getAttribute('width') || '0', 10), mh = parseInt(img.getAttribute('height') || '0', 10);
            const nw = bm.naturalWidth || bm.width || 400, nh = bm.naturalHeight || bm.height || 300;
            img.setAttribute('width', String(mw || Math.min(nw, 640)));
            img.setAttribute('height', String(mh || Math.round((mw || Math.min(nw, 640)) * nh / (nw || 1))));
          }
        } else if (src.startsWith('lnrow://')) {
          const row = rows.get(src.slice(8));
          if (row) { img.setAttribute('src', await X.renderRowPng(row, cache)); img.setAttribute('width', String(Math.round(row.width || 820))); img.setAttribute('height', String(Math.round(row.height || 240))); img.setAttribute('alt', '图片行'); }
          else img.remove();
        } else if (src.startsWith('lnset://')) {
          const setEntry = sets.get(src.slice(8));
          if (setEntry) { const altTitle = setEntry.title || (window.LNEditor && LNEditor.deriveSetTitle ? LNEditor.deriveSetTitle(setEntry.plain || innerTextOfHtml(setEntry.html || '')).title : innerTextOfHtml(setEntry.html || '').slice(0, 18)); img.setAttribute('src', X.renderSetPng(setEntry)); img.setAttribute('width', '158'); img.setAttribute('height', '96'); img.setAttribute('alt', `文字集：${altTitle}`); }
          else img.remove();
        }
      } catch (e) { img.remove(); }
    }
    return root;
  };

  function sanitizedDom(html) {
    const wrap = document.createElement('div');
    wrap.innerHTML = window.LNEditor.sanitizeForExport(html || '');
    return wrap;
  }

  const HTML_STYLE = `
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body { margin: 0; background: #f2e8d8; color: #35251b; font-family: "Microsoft YaHei UI","Microsoft YaHei","Segoe UI",sans-serif; line-height: 1.9; }
    .sheet { width: min(820px, calc(100% - 40px)); margin: 46px auto 70px; padding: 55px 64px 72px; background: #fffdf8; border: 1px solid #e4d3bb; border-top: 2px solid #c99057; border-radius: 4px 4px 9px 9px; box-shadow: 0 18px 54px rgba(72,45,22,.12); }
    .kicker { font-size: 11px; letter-spacing: .06em; color: #a56c45; margin-bottom: 13px; }
    h1 { font-family: Georgia,"Noto Serif SC","Songti SC","SimSun",serif; font-weight: 600; font-size: 35px; line-height: 1.35; margin: 0 0 12px; color: #2c1c13; }
    .meta { color: #99836e; font-size: 11.5px; padding-bottom: 20px; margin-bottom: 27px; border-bottom: 1px solid #e8d7bf; }
    .content { font-size: 15.5px; }
    .content p { margin: 0 0 .72em; white-space: pre-wrap; }
    .content h1,.content h2,.content h3,.content h4 { font-family: Georgia,"Noto Serif SC","Songti SC","SimSun",serif; line-height: 1.48; margin: 1.25em 0 .5em; color: #2e1d13; }
    .content h1 { font-size: 29px; } .content h2 { font-size: 23px; } .content h3 { font-size: 19px; }
    .content ul,.content ol { padding-left: 1.7em; margin: .2em 0 1em; }
    .content li { margin: .22em 0; } .content li::marker { color: #b8774c; }
    .content blockquote { margin: 1em 0; padding: .45em 1em; border-left: 3px solid #d2a269; background: #fbf3e6; color: #614b3b; font-family: Georgia,"Songti SC","SimSun",serif; }
    .content table { width: 100%; border-collapse: collapse; margin: 16px 0 20px; font-size: .93em; }
    .content td,.content th { border: 1px solid #d9c4a5; padding: 8px 12px; vertical-align: top; text-align: left; }
    .content tr:first-child td,.content th { background: #f8eddb; }
    .content td p { margin: 0 0 .2em; } .content td p:last-child { margin-bottom: 0; }
    .content img { max-width: 100%; height: auto; border-radius: 6px; }
    .content a { color: #a5542e; text-decoration: underline; text-underline-offset: 3px; }
    .content hr { border: 0; height: 1px; background: #e4d3bb; margin: 25px 0; }
    .content mark { background: #f6dba9; }
    .foot { margin-top: 44px; padding-top: 16px; border-top: 1px solid #ecdfcd; color: #ad9781; font-size: 10.5px; letter-spacing: .1em; }
    @media print { body { background: #fff; } .sheet { width: auto; margin: 0; border: 0; box-shadow: none; padding: 28px; } }
  `;

  X.buildHtml = async function (bundle, cache) {
    const note = bundle.note;
    const dom = sanitizedDom(note.content_html);
    await X.resolveImages(dom, bundle, cache);
    const title = escapeHtml(note.title || '无标题笔记');
    const updated = escapeHtml(note.updated_at || '');
    const folder = escapeHtml(note.folder_path || '我的文件');
    return `<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>${title}</title>\n<style>${HTML_STYLE}</style>\n</head>\n<body>\n<article class="sheet">\n<div class="kicker">${folder}</div>\n<h1>${title}</h1>\n<div class="meta">更新于 ${updated} · LifeNotes 木星书房</div>\n<div class="content">${dom.innerHTML}</div>\n<div class="foot">LIFENOTES · LOCAL NOTES</div>\n</article>\n</body>\n</html>\n`;
  };

  /* ------------------------------- Markdown ------------------------------- */
  const mdEsc = (s) => String(s || '').replace(/([\\`*_{}\[\]<>#+\-!|])/g, (c) => (c === '\n' ? c : '\\' + c));
  function mdInline(node, ctx) {
    if (node.nodeType === 3) {
      let t = node.nodeValue.replace(/\u00a0/g, ' ');
      if (!t.trim() && t.includes('\n')) return '';
      return mdEsc(t.replace(/\s+/g, ' '));
    }
    if (node.nodeType !== 1) return '';
    const tag = node.tagName.toLowerCase();
    if (tag === 'br') return '  \n';
    if (tag === 'img') {
      const src = node.getAttribute('src') || '';
      if (src.startsWith('data:')) {
        const info = dataUrlInfo(src);
        if (!info) return '';
        const n = ++ctx.imageCount;
        const filename = `image_${String(n).padStart(2, '0')}.${info.ext}`;
        ctx.assets.push({ rel: `${ctx.assetsDir}/${filename}`, bytes: info.bytes });
        const alt = (node.getAttribute('alt') || '图片').replace(/[\[\]]/g, '');
        return `![${alt}](<${ctx.assetsDir}/${filename}>)`;
      }
      if (/^https?:\/\//i.test(src)) return `![${node.getAttribute('alt') || '图片'}](${src})`;
      return '';
    }
    const kids = Array.from(node.childNodes).map((n) => mdInline(n, ctx)).join('');
    if (!kids) return '';
    if (tag === 'strong' || tag === 'b') return `**${kids.trim()}**`;
    if (tag === 'em' || tag === 'i') return `*${kids.trim()}*`;
    if (tag === 'u') return `<u>${kids}</u>`;
    if (tag === 's' || tag === 'strike' || tag === 'del') return `~~${kids.trim()}~~`;
    if (tag === 'code') return `\`${kids.replace(/`/g, '\\`')}\``;
    if (tag === 'a') { const href = node.getAttribute('href') || ''; return href ? `[${kids.trim()}](${href})` : kids; }
    if (tag === 'span' || tag === 'font') {
      const col = extractColor(node.getAttribute('style') || '');
      return col ? `<span style="color:${col}">${kids}</span>` : kids;
    }
    return kids;
  }
  function extractColor(style) {
    const m = /(?:^|;)\s*color\s*:\s*([^;]+)/i.exec(style || '');
    if (!m) return '';
    const val = m[1].trim();
    return /^(#[0-9a-f]{3,8}|rgba?\([^)]+\)|[a-z]+)$/i.test(val) ? val : '';
  }
  function mdTable(table, ctx) {
    const rows = Array.from(table.querySelectorAll('tr'));
    if (!rows.length) return '';
    const matrix = rows.map((tr) => Array.from(tr.children).filter((c) => /^(td|th)$/i.test(c.tagName)).map((cell) => {
      const text = Array.from(cell.childNodes).map((n) => mdInline(n, ctx)).join('').replace(/\n/g, '<br>').replace(/\|/g, '\\|').trim();
      return text || ' ';
    }));
    const cols = Math.max(...matrix.map((r) => r.length), 1);
    matrix.forEach((r) => { while (r.length < cols) r.push(' '); });
    const out = [`| ${matrix[0].join(' | ')} |`, `| ${Array(cols).fill('---').join(' | ')} |`];
    matrix.slice(1).forEach((r) => out.push(`| ${r.join(' | ')} |`));
    return out.join('\n');
  }
  function mdList(list, ctx, depth) {
    const ordered = list.tagName.toLowerCase() === 'ol';
    let index = 0;
    const lines = [];
    for (const li of Array.from(list.children)) {
      if (li.tagName.toLowerCase() !== 'li') continue;
      index++;
      let inline = '';
      const nested = [];
      for (const child of Array.from(li.childNodes)) {
        if (child.nodeType === 1 && /^(ul|ol)$/i.test(child.tagName)) nested.push(child);
        else if (child.nodeType === 1 && child.tagName.toLowerCase() === 'p') inline += mdInline(child, ctx).trim() + ' ';
        else inline += mdInline(child, ctx);
      }
      inline = inline.replace(/\s+/g, ' ').trim();
      const prefix = ordered ? `${index}. ` : '- ';
      lines.push(`${'  '.repeat(depth)}${prefix}${inline}`);
      for (const nl of nested) {
        const sub = mdList(nl, ctx, depth + 1);
        if (sub) lines.push(sub);
      }
    }
    return lines.join('\n');
  }
  function mdBlocks(node, ctx, depth = 0) {
    const out = [];
    let inlineBuf = '';
    function flushInline() {
      const s = inlineBuf.trim();
      if (s) out.push(s);
      inlineBuf = '';
    }
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === 3) {
        if (child.nodeValue.trim()) inlineBuf += mdInline(child, ctx);
        continue;
      }
      if (child.nodeType !== 1) continue;
      const tag = child.tagName.toLowerCase();
      if (/^h[1-6]$/.test(tag)) { flushInline(); const t = mdInline(child, ctx).replace(/\s+/g, ' ').trim(); if (t) out.push(`${'#'.repeat(Number(tag[1]))} ${t}`); }
      else if (tag === 'p') { flushInline(); const t = mdInline(child, ctx).trim(); if (t) out.push(t); }
      else if (tag === 'div') { flushInline(); const sub = mdBlocks(child, ctx, depth); if (sub) out.push(sub); }
      else if (tag === 'ul' || tag === 'ol') { flushInline(); const s = mdList(child, ctx, depth); if (s) out.push(s); }
      else if (tag === 'table') { flushInline(); const s = mdTable(child, ctx); if (s) out.push(s); }
      else if (tag === 'blockquote') { flushInline(); const s = mdBlocks(child, ctx, depth).split('\n').map((l) => '> ' + l).join('\n'); if (s) out.push(s); }
      else if (tag === 'pre') { flushInline(); const raw = child.textContent.replace(/\n$/, ''); out.push('```\n' + raw + '\n```'); }
      else if (tag === 'hr') { flushInline(); out.push('---'); }
      else if (tag === 'br') { inlineBuf += '\n'; }
      else if (tag === 'img') { inlineBuf += mdInline(child, ctx); }
      else { inlineBuf += mdInline(child, ctx); }
    }
    flushInline();
    return out.join('\n\n');
  }
  X.buildMarkdown = async function (bundle, baseName, cache) {
    const dom = sanitizedDom(bundle.note.content_html);
    await X.resolveImages(dom, bundle, cache);
    const ctx = { assets: [], assetsDir: `${baseName}_assets`, imageCount: 0 };
    let body = mdBlocks(dom, ctx).trim();
    const title = String(bundle.note.title || '无标题笔记');
    const head = `# ${title.replace(/\n/g, ' ')}\n\n> 更新于 ${bundle.note.updated_at || ''} · ${bundle.note.folder_path || '我的文件'}\n\n`;
    return { text: head + body + '\n', assets: ctx.assets };
  };

  /* --------------------------------- DOCX --------------------------------- */
  function u32(n) { return new Uint8Array([n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255]); }
  const CRC_TABLE = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1); t[n] = c >>> 0; } return t; })();
  function crc32(bytes) { let c = 0xffffffff; for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; }
  function zipStore(files) {
    const now = new Date();
    const dosTime = ((now.getHours() & 31) << 11) | ((now.getMinutes() & 63) << 5) | ((now.getSeconds() >> 1) & 31);
    const dosDate = (((Math.max(now.getFullYear(), 1980) - 1980) & 127) << 9) | (((now.getMonth() + 1) & 15) << 5) | (now.getDate() & 31);
    const locals = [], centrals = []; let offset = 0;
    for (const f of files) {
      const name = enc.encode(f.name); const data = f.bytes; const crc = crc32(data);
      const lh = new Uint8Array(30 + name.length); const dv = new DataView(lh.buffer);
      dv.setUint32(0, 0x04034b50, true); dv.setUint16(4, 20, true); dv.setUint16(6, 0x0800, true); dv.setUint16(8, 0, true);
      dv.setUint16(10, dosTime, true); dv.setUint16(12, dosDate, true); dv.setUint32(14, crc, true); dv.setUint32(18, data.length, true); dv.setUint32(22, data.length, true);
      dv.setUint16(26, name.length, true); dv.setUint16(28, 0, true); lh.set(name, 30);
      locals.push(lh, data);
      const ch = new Uint8Array(46 + name.length); const cv = new DataView(ch.buffer);
      cv.setUint32(0, 0x02014b50, true); cv.setUint16(4, 0x0314, true); cv.setUint16(6, 20, true); cv.setUint16(8, 0x0800, true); cv.setUint16(10, 0, true);
      cv.setUint16(12, dosTime, true); cv.setUint16(14, dosDate, true); cv.setUint32(16, crc, true); cv.setUint32(20, data.length, true); cv.setUint32(24, data.length, true);
      cv.setUint16(28, name.length, true); cv.setUint16(30, 0, true); cv.setUint16(32, 0, true); cv.setUint16(34, 0, true); cv.setUint16(36, 0, true); cv.setUint32(38, 0, true); cv.setUint32(42, offset, true); ch.set(name, 46);
      centrals.push(ch); offset += lh.length + data.length;
    }
    const cdSize = centrals.reduce((a, c) => a + c.length, 0);
    const end = new Uint8Array(22); const ev = new DataView(end.buffer);
    ev.setUint32(0, 0x06054b50, true); ev.setUint16(8, files.length, true); ev.setUint16(10, files.length, true); ev.setUint32(12, cdSize, true); ev.setUint32(16, offset, true);
    const total = offset + cdSize + 22; const out = new Uint8Array(total); let pos = 0;
    [...locals, ...centrals, end].forEach((part) => { out.set(part, pos); pos += part.length; });
    return out;
  }
  function colorHex(style) {
    const c = extractColor(style); if (!c) return '';
    if (/^#[0-9a-f]{6}$/i.test(c)) return c.slice(1).toUpperCase();
    if (/^#[0-9a-f]{3}$/i.test(c)) return c.slice(1).split('').map((x) => x + x).join('').toUpperCase();
    let m = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i.exec(c);
    if (m) return [m[1], m[2], m[3]].map((x) => Math.max(0, Math.min(255, Number(x))).toString(16).padStart(2, '0')).join('').toUpperCase();
    const named = { black: '000000', red: 'D0021B', blue: '1A73E8', green: '1E8E3E', white: 'FFFFFF', gray: '777777', grey: '777777' };
    return named[c.toLowerCase()] || '';
  }
  function runXml(text, fmt) {
    if (!text) return '';
    const props = [];
    props.push(`<w:rFonts w:ascii="Microsoft YaHei" w:hAnsi="Microsoft YaHei" w:eastAsia="Microsoft YaHei"/>`);
    if (fmt.bold) props.push('<w:b/><w:bCs/>');
    if (fmt.italic) props.push('<w:i/><w:iCs/>');
    if (fmt.underline) props.push('<w:u w:val="single"/>');
    if (fmt.strike) props.push('<w:strike/>');
    if (fmt.color) props.push(`<w:color w:val="${fmt.color}"/>`);
    if (fmt.size) props.push(`<w:sz w:val="${fmt.size}"/><w:szCs w:val="${fmt.size}"/>`);
    if (fmt.shading) props.push(`<w:shd w:val="clear" w:color="auto" w:fill="${fmt.shading}"/>`);
    const parts = String(text).replace(/\r\n/g, '\n').split('\n');
    let body = '';
    parts.forEach((part, i) => { if (i) body += '<w:br/>'; if (part) body += `<w:t xml:space="preserve">${escXml(part)}</w:t>`; });
    return `<w:r><w:rPr>${props.join('')}</w:rPr>${body}</w:r>`;
  }
  function drawingXml(ctx, image, relId) {
    const maxEmu = 5943600;
    let cx = Math.max(1, Number(image.width) || 320) * 9525, cy = Math.max(1, Number(image.height) || 240) * 9525;
    if (cx > maxEmu) { cy = Math.round(cy * maxEmu / cx); cx = maxEmu; }
    const id = ++ctx.drawingId;
    return `<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="${cx}" cy="${cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:docPr id="${id}" name="Picture ${id}"/><wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="${id}" name="${escXml(image.filename)}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="${relId}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>`;
  }
  function registerImage(ctx, img) {
    const info = dataUrlInfo(img.getAttribute('src') || '');
    if (!info) return '';
    ctx.imageSeq = (ctx.imageSeq || 0) + 1;
    const filename = `image${ctx.imageSeq}.${info.ext}`;
    const relId = `rId${ctx.images.length + 2}`;
    let width = parseFloat(img.getAttribute('width') || '0'), height = parseFloat(img.getAttribute('height') || '0');
    if (!width || !height) { width = width || 320; height = height || 240; }
    ctx.images.push({ filename, relId, bytes: info.bytes, mime: info.mime || extMime(info.ext) });
    return drawingXml(ctx, { width, height, filename }, relId);
  }
  function collectInline(node, fmt, ctx, out) {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === 3) {
        const text = child.nodeValue.replace(/\u00a0/g, ' ').replace(/\s+/g, (m) => (m.includes('\n') ? ' ' : m));
        if (text) out.push(runXml(text, fmt));
      } else if (child.nodeType === 1) {
        const tag = child.tagName.toLowerCase();
        if (tag === 'br') { out.push('<w:r><w:br/></w:r>'); continue; }
        if (tag === 'img') { const d = registerImage(ctx, child); if (d) out.push(d); continue; }
        const nf = { ...fmt };
        if (tag === 'b' || tag === 'strong') nf.bold = true;
        if (tag === 'i' || tag === 'em') nf.italic = true;
        if (tag === 'u') nf.underline = true;
        if (tag === 's' || tag === 'strike' || tag === 'del') nf.strike = true;
        const style = child.getAttribute('style') || '';
        if (/font-weight\s*:\s*(700|800|900|bold)/i.test(style)) nf.bold = true;
        if (/font-style\s*:\s*italic/i.test(style)) nf.italic = true;
        if (/text-decoration[^;]*underline/i.test(style)) nf.underline = true;
        if (/text-decoration[^;]*line-through/i.test(style)) nf.strike = true;
        const col = colorHex(style); if (col) nf.color = col;
        if (tag === 'a') nf.color = nf.color || 'A5542E';
        collectInline(child, nf, ctx, out);
      }
    }
  }
  function paraXml(inner, opts = {}) {
    const pPr = ['<w:pPr>'];
    if (opts.align) pPr.push(`<w:jc w:val="${opts.align}"/>`);
    pPr.push(`<w:spacing w:before="${opts.before || 0}" w:after="${opts.after ?? 130}" w:line="${opts.line || 340}" w:lineRule="auto"/>`);
    if (opts.indent) pPr.push(`<w:ind w:left="${opts.indent}" w:hanging="240"/>`);
    if (opts.border) pPr.push('<w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="D2A269"/></w:pBdr>');
    if (opts.shading) pPr.push(`<w:shd w:val="clear" w:color="auto" w:fill="${opts.shading}"/>`);
    pPr.push('</w:pPr>');
    return `<w:p>${pPr.join('')}${inner || '<w:r><w:t xml:space="preserve"></w:t></w:r>'}</w:p>`;
  }
  function docxBlocks(node, ctx, baseFmt, options = {}) {
    const out = [];
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === 3) {
        if (child.nodeValue.trim()) { const runs = []; collectInline(child, baseFmt, ctx, runs); if (runs.length) out.push(paraXml(runs.join(''), options)); }
        continue;
      }
      if (child.nodeType !== 1) continue;
      const tag = child.tagName.toLowerCase();
      if (/^h[1-6]$/.test(tag)) {
        const lvl = Number(tag[1]); const fmt = { ...baseFmt, bold: true, size: lvl === 1 ? 42 : lvl === 2 ? 34 : 28 };
        const runs = []; collectInline(child, fmt, ctx, runs);
        out.push(paraXml(runs.join(''), { before: 240, after: 140, line: 300 }));
      } else if (tag === 'p') {
        const runs = []; collectInline(child, baseFmt, ctx, runs);
        if (runs.length) out.push(paraXml(runs.join(''), options)); else out.push(paraXml('', { after: 80, ...options }));
      } else if (tag === 'div') {
        out.push(docxBlocks(child, ctx, baseFmt, options));
      } else if (tag === 'ul' || tag === 'ol') {
        let idx = 0;
        for (const li of Array.from(child.children)) {
          if (li.tagName.toLowerCase() !== 'li') continue;
          idx++;
          const runs = [];
          const nested = Array.from(li.children).filter((x) => /^(ul|ol)$/i.test(x.tagName));
          if (nested.length) nested.forEach((n) => n.remove());
          collectInline(li, baseFmt, ctx, runs);
          let prefix = tag === 'ol' ? `${idx}. ` : '• ';
          runs.unshift(runXml(prefix, { ...baseFmt, bold: true, color: 'B8774C' }));
          out.push(paraXml(runs.join(''), { indent: 420, after: 70, line: 330, ...options }));
          for (const n of nested) out.push(docxBlocks(n, ctx, baseFmt, { ...options, indent: 720 }));
        }
      } else if (tag === 'table') {
        out.push(docxTable(child, ctx, baseFmt));
      } else if (tag === 'blockquote') {
        out.push(docxBlocks(child, ctx, { ...baseFmt, color: '604B3B' }, { ...options, border: true, shading: 'FBF3E6', indent: 180, after: 100 }));
      } else if (tag === 'pre') {
        String(child.textContent || '').replace(/\n$/, '').split('\n').forEach((line) => out.push(paraXml(runXml(line || ' ', { ...baseFmt, font: 'Consolas', size: 19, shading: 'F5EAD9' }), { after: 30, line: 280, ...options })));
      } else if (tag === 'hr') {
        out.push(paraXml('<w:r><w:pict><v:rect xmlns:v="urn:schemas-microsoft-com:vml" style="width:0;height:1pt" strokecolor="E4D3BB"/></w:pict></w:r>', { after: 160 }));
      } else if (tag === 'img') {
        const d = registerImage(ctx, child); if (d) out.push(paraXml(d, { after: 150, ...options }));
      } else {
        const runs = []; collectInline(child, baseFmt, ctx, runs); if (runs.length) out.push(paraXml(runs.join(''), options));
      }
    }
    return out.join('');
  }
  function docxTable(table, ctx, baseFmt) {
    const rows = Array.from(table.querySelectorAll('tr'));
    const cols = Math.max(1, ...rows.map((tr) => Array.from(tr.children).filter((c) => /^(td|th)$/i.test(c.tagName)).length));
    const colW = Math.floor(9026 / cols);
    let xml = '<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblInd w:w="0" w:type="dxa"/><w:tblLayout w:type="fixed"/><w:tblBorders><w:top w:val="single" w:sz="6" w:space="0" w:color="D9C4A5"/><w:left w:val="single" w:sz="6" w:space="0" w:color="D9C4A5"/><w:bottom w:val="single" w:sz="6" w:space="0" w:color="D9C4A5"/><w:right w:val="single" w:sz="6" w:space="0" w:color="D9C4A5"/><w:insideH w:val="single" w:sz="6" w:space="0" w:color="D9C4A5"/><w:insideV w:val="single" w:sz="6" w:space="0" w:color="D9C4A5"/></w:tblBorders><w:tblCellMar><w:top w:w="80" w:type="dxa"/><w:left w:w="110" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/><w:right w:w="110" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>' + Array(cols).fill(`<w:gridCol w:w="${colW}"/>`).join('') + '</w:tblGrid>';
    rows.forEach((tr, ri) => {
      xml += '<w:tr>';
      for (const cell of Array.from(tr.children)) {
        if (!/^(td|th)$/i.test(cell.tagName)) continue;
        const fmt = { ...baseFmt, bold: ri === 0 || cell.tagName.toLowerCase() === 'th' };
        const runs = []; collectInline(cell, fmt, ctx, runs);
        const p = paraXml(runs.join(''), { after: 0, line: 300 });
        xml += `<w:tc><w:tcPr><w:tcW w:w="${colW}" w:type="dxa"/>${ri === 0 ? '<w:shd w:val="clear" w:color="auto" w:fill="F8EDDB"/>' : ''}<w:vAlign w:val="top"/></w:tcPr>${p}</w:tc>`;
      }
      xml += '</w:tr>';
    });
    xml += '</w:tbl><w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>';
    return xml;
  }
  X.docxFromDom = function (dom, note, ctx) {
    const body = docxBlocks(dom, ctx, { size: 22, color: '39291F' });
    const documentXml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><w:body>${body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/><w:cols w:space="720"/><w:docGrid w:linePitch="312"/></w:sectPr></w:body></w:document>`;
    const contentTypes = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="jpg" ContentType="image/jpeg"/><Default Extension="jpeg" ContentType="image/jpeg"/><Default Extension="gif" ContentType="image/gif"/><Default Extension="bmp" ContentType="image/bmp"/><Default Extension="webp" ContentType="image/webp"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/><Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>`;
    const rels = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/></Relationships>`;
    const style = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Microsoft YaHei" w:hAnsi="Microsoft YaHei" w:eastAsia="Microsoft YaHei"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US" w:eastAsia="zh-CN"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="130" w:line="340" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>`;
    let relXml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>';
    ctx.images.forEach((im) => { relXml += `<Relationship Id="${im.relId}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/${im.filename}"/>`; });
    relXml += '</Relationships>';
    const iso = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
    const core = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>${escXml(note.title || '')}</dc:title><dc:creator>LifeNotes</dc:creator><cp:lastModifiedBy>LifeNotes</cp:lastModifiedBy><dcterms:created xsi:type="dcterms:W3CDTF">${iso}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">${iso}</dcterms:modified></cp:coreProperties>`;
    const app = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>LifeNotes 木星书房</Application><AppVersion>3.0000</AppVersion></Properties>';
    const files = [
      { name: '[Content_Types].xml', bytes: enc.encode(contentTypes) },
      { name: '_rels/.rels', bytes: enc.encode(rels) },
      { name: 'docProps/core.xml', bytes: enc.encode(core) },
      { name: 'docProps/app.xml', bytes: enc.encode(app) },
      { name: 'word/document.xml', bytes: enc.encode(documentXml) },
      { name: 'word/styles.xml', bytes: enc.encode(style) },
      { name: 'word/_rels/document.xml.rels', bytes: enc.encode(relXml) },
    ];
    ctx.images.forEach((im) => files.push({ name: `word/media/${im.filename}`, bytes: im.bytes }));
    return zipStore(files);
  };
  X.buildDocx = async function (bundle, cache) {
    const dom = sanitizedDom(bundle.note.content_html);
    await X.resolveImages(dom, bundle, cache);
    const ctx = { images: [], drawingId: 0, imageSeq: 0 };
    return X.docxFromDom(dom, bundle.note, ctx);
  };

  /* Build all files for one note. baseName has no extension and is also the
   * relative folder/file prefix inside the selected export destination. */
  X.buildNoteFiles = async function (bundle, format, baseName, cache) {
    cache = cache || new Map();
    const files = [];
    if (format === 'html') {
      const html = await X.buildHtml(bundle, cache);
      files.push({ relative_path: `${baseName}.html`, bytes: enc.encode(html), mime: 'text/html' });
    } else if (format === 'md') {
      const md = await X.buildMarkdown(bundle, baseName, cache);
      files.push({ relative_path: `${baseName}.md`, bytes: enc.encode(md.text), mime: 'text/markdown' });
      for (const a of md.assets) files.push({ relative_path: a.rel, bytes: a.bytes, mime: extMime(a.rel.split('.').pop()) });
    } else if (format === 'docx') {
      const bytes = await X.buildDocx(bundle, cache);
      files.push({ relative_path: `${baseName}.docx`, bytes, mime: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
    } else throw new Error('不支持的导出格式');
    return files;
  };
  X.safeFilename = function (title, ext) {
    let s = String(title || '未命名笔记').replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/[. ]+$/g, '').trim();
    if (!s) s = '未命名笔记';
    if (s.length > 72) s = s.slice(0, 72).trim();
    return ext ? `${s}.${ext}` : s;
  };
  X.bufToBase64 = function (bytes) { return b64(bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes)); };
})();
