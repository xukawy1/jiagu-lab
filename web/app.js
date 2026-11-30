const $ = (s) => document.querySelector(s);
const el = (tag, cls, html) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (html !== undefined) n.innerHTML = html;
  return n;
};
const esc = (s) => String(s ?? '').replace(/[&<>"']/g,
  c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function api(url, opts) {
  const r = await fetch(url, opts);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}
function toast(msg) {
  const t = $('#toast'); t.textContent = msg; t.style.display = 'block';
  clearTimeout(toast._t); toast._t = setTimeout(() => t.style.display = 'none', 2600);
}

let current = null;
let samples = [];
let userBitmap = null;
let lastAnalysis = null;
let sentenceList = [];
let pickedSample = null;
let pickedDecipher = null;

/* ---- 字形缩略图：直接画出 40×40 位图，不再靠文件名辨认 ---- */
function paintGlyph(cv, bitmap) {
  const S = 40, px = cv.width / S;
  const ctx = cv.getContext('2d');
  ctx.clearRect(0, 0, cv.width, cv.height);
  if (!bitmap) return;
  ctx.fillStyle = '#e9e2d4';
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      const v = typeof bitmap === 'string' ? bitmap.charCodeAt(y * S + x) === 49 : bitmap[y * S + x];
      if (v) ctx.fillRect(x * px, y * px, px, px);
    }
  }
}

function buildPicker(box, items, onPick) {
  box.innerHTML = '';
  const cells = new Map();
  for (const g of items) {
    const cell = el('div', 'gp');
    cell.title = `${g.key} · 来源 ${g.source} · 类 ${g.category} · ${g.original_size ? g.original_size[2] + '×' + g.original_size[3] : ''}`;
    const cv = document.createElement('canvas');
    cv.width = 40; cv.height = 40;
    paintGlyph(cv, g.bitmap);
    cell.appendChild(cv);
    cell.appendChild(el('b', '', g.key.replace(/^U/, '').replace(/^0+(?=\d)/, '')));
    cell.addEventListener('click', () => {
      cells.forEach(c => c.classList.remove('on'));
      cell.classList.add('on');
      onPick(g);
    });
    box.appendChild(cell);
    cells.set(g.key, cell);
  }
  return cells;
}

async function initStats() {
  const s = await api('/api/stats');
  const c = s.counts;
  const items = [
    [c.vector_glyphs, '矢量字形（已加载）'],
    [c.vector_unidentified, '矢量字形未识别'],
    [c.undeciphered_samples, '未释读图像样本'],
    [c.deciphered_categories, '已释读类别映射'],
    [c.image_dict_entries, '字图索引条目'],
    [c.evolution_characters, '含演变信息字头']
  ];
  $('#stats').innerHTML = items.map(([v, k]) =>
    `<div class="stat"><b>${v}</b><span>${k}</span></div>`).join('');
}

async function loadSources() {
  const src = await api('/api/sources');
  const box = $('#source-list');
  box.innerHTML = '';
  for (const [key, s] of Object.entries(src)) {
    const card = el('div', 'source');
    card.innerHTML = `<h3>${esc(s.name || key)}</h3>`;
    for (const [k, v] of Object.entries(s)) {
      if (k === 'name') continue;
      if (typeof v === 'string' && v.startsWith('http')) {
        const a = el('a', '', esc(v)); a.href = v; a.target = '_blank'; a.rel = 'noopener';
        card.appendChild(el('p', '', esc(k) + '：')); card.appendChild(a);
      } else if (typeof v === 'object' && v && !Array.isArray(v)) {
        card.appendChild(el('p', '', esc(k) + '：' +
          Object.entries(v).map(([a, b]) => `${a} ${b}`).join('、')));
      } else {
        card.appendChild(el('p', '', esc(k) + '：' + esc(v)));
      }
    }
    box.appendChild(card);
  }
}

function glyphPreview(g, big) {
  if (g.kind === 'image' || g.image) {
    return `<img src="/image/${esc(g.image.split('/').pop())}" alt="未释读字形">`;
  }
  return `<div class="svgwrap">${g.svg || ''}</div>`;
}

function cardHtml(g) {
  const label = g.char || ('未识字 ' + g.key.slice(1));
  const sub = g.kind === 'vector'
    ? `编号 ${g.glyph_id} · ${g.pinyin || '—'}`
    : `${esc(g.source)} · ${esc(g.category)}`;
  const badge = g.status === 'undeciphered' ? '<span class="badge u">未释读</span>'
    : (g.status === 'unidentified' ? '<span class="badge u">未识别</span>'
    : '<span class="badge">已释读</span>');
  return `<div class="glyph">${glyphPreview(g)}</div>
    <div class="title">${esc(label)}</div><div class="sub">${sub}</div><div>${badge}</div>`;
}

async function runSearch() {
  const p = new URLSearchParams();
  p.set('q', $('#q').value); p.set('status', $('#status').value);
  p.set('limit', $('#limit').value);
  p.set('min_strokes', $('#min-strokes').value);
  p.set('min_components', $('#min-components').value);
  p.set('max_symmetry', (Number($('#max-symmetry').value) / 10).toFixed(1));
  if ($('#only-note').checked) p.set('require_note', '1');
  const data = await api('/api/search?' + p);
  const grid = $('#grid'); grid.innerHTML = '';
  $('#result-count').textContent = `共 ${data.results.length} 条`;
  for (const g of data.results) {
    const card = el('div', 'card', cardHtml(g));
    if (current && current.key === g.key) card.classList.add('sel');
    card.onclick = () => {
      document.querySelectorAll('.card').forEach(c => c.classList.remove('sel'));
      card.classList.add('sel'); showDetail(g.key);
    };
    grid.appendChild(card);
  }
  if (!data.results.length) grid.appendChild(el('div', 'muted', '没有匹配的字形，试试放宽条件。'));
}

async function showDetail(key) {
  const d = await api('/api/detail?key=' + encodeURIComponent(key));
  const box = $('#detail');
  const f = d.features;
  const bars = [
    ['笔画密度', f.density * 4, f.density.toFixed(3)],
    ['独立部件', f.components / 6, f.components],
    ['左右对称', f.symmetry_vertical, f.symmetry_vertical.toFixed(2)],
    ['上下对称', f.symmetry_horizontal, f.symmetry_horizontal.toFixed(2)],
    ['封闭笔画', f.closed_strokes / 6, f.closed_strokes],
    ['方向熵', f.orientation_entropy, f.orientation_entropy.toFixed(2)]
  ].map(([n, v, t]) => `<div class="fbar"><span>${n}</span><div class="track">
      <div class="fill" style="width:${Math.max(0, Math.min(100, v * 100))}%"></div>
      </div><em>${t}</em></div>`).join('');
  const timeline = (d.eras || []).map(e =>
    `<span>${esc(e.name)} · ${e.images || 0} 字形</span>`).join('') || '<span class="muted">该字头暂无演变索引</span>';
  const sim = (d.similar || []).map(s =>
    `<div>${s.svg}<b>${(s.match * 100).toFixed(1)}%</b><br>${esc(s.char || s.key)}<br>
     <span class="muted">${s.pinyin || '—'}</span></div>`).join('');
  const notes = [d.identity_note, d.composition_note].filter(Boolean).join(' / ');
  const sourceLine = d.source ? `来源标签：${esc(d.source)} · ${esc(d.category)}` :
    `字形编号：${esc(d.glyph_id)}　现代字：${esc(d.char || '未识别')}　拼音：${esc(d.pinyin || '—')}`;
  box.innerHTML = `
    <div class="dhead"><div class="big">${glyphPreview(d)}</div>
      <div><h3>${esc(d.char || '未释读 ' + d.key.slice(1))}</h3>
      <span class="badge ${d.status !== 'identified' ? 'u' : ''}">${esc(d.status)}</span></div></div>
    <div class="kv"><span>标识</span><span>${esc(d.key)}</span>
      <span>状态</span><span>${esc(d.status)}</span>
      <span>置信度</span><span>${esc(d.confidence || '未提供')}</span>
      <span>来源变体</span><span>${esc(d.n_source_variants || '—')}</span></div>
    <div class="notes">${sourceLine}</div>
    <div class="hintbox"><b>构形提示：${esc(d.construction.hint)}</b>
      ${d.construction.notes.map(n => `<p>· ${esc(n)}</p>`).join('')}</div>
    <div class="feat"><h2 style="margin-top:18px">结构特征</h2>${bars}</div>
    <div class="feat"><h2 style="margin-top:18px">跨朝代字形</h2><div class="timeline">${timeline}</div></div>
    <div class="feat"><h2 style="margin-top:18px">相似字形（字形层候选）</h2><div class="sim">${sim}</div>
      <p class="muted" style="line-height:1.6">相似度仅按轮廓与结构特征计算，未包含辞例与文献证据。</p></div>
    ${notes ? `<div class="notes"><b>原始备注：</b>${esc(notes)}</div>` : ''}`;
}

async function loadUnknownSamples() {
  const d = await api('/api/samples?status=undeciphered&limit=200');
  samples = d.results;
  if (!samples.length) return;
  buildPicker($('#sample-picker'), samples, (g) => {
    pickedSample = g; userBitmap = null;
    $('#sample-picked').innerHTML = `<b>${esc(g.key)}</b> · 来源 ${esc(g.source)} · 类 ${esc(g.category)} · 轮廓 ${g.features && g.features.components != null ? g.features.components : '—'} 部件`;
    showBitmap(g.bitmap);
    current = null;
  });
  buildPicker($('#decipher-sample'), samples.slice(0, 150), (g) => {
    pickedDecipher = g; userBitmap = null;
    $('#decipher-picked').innerHTML = `<b>${esc(g.key)}</b> · 来源 ${esc(g.source)} · 类 ${esc(g.category)} · 轮廓 ${g.features && g.features.components != null ? g.features.components : '—'} 部件`;
  });
}

async function loadSentenceList() {
  const d = await api('/api/sentence_list?limit=60');
  sentenceList = d.results || [];
  const sel = $('#sentence-select');
  for (const s of sentenceList) {
    const text = s.text.length > 22 ? s.text.slice(0, 22) + '…' : s.text;
    const o = el('option', '', `${s.rubbing || '—'} · ${text}`);
    o.value = s.id; sel.appendChild(o);
  }
  $('#decipher-status').textContent = sentenceList.length
    ? `已加载 ${sentenceList.length} 条含空缺字的辞例` : '辞例层未加载';
}

function showBitmap(bitmap) {
  const cv = $('#canvas'), ctx = cv.getContext('2d');
  ctx.fillStyle = '#100e0b'; ctx.fillRect(0, 0, 240, 240);
  ctx.fillStyle = '#e9e2d4';
  for (let y = 0; y < 40; y++) for (let x = 0; x < 40; x++)
    if (bitmap[y * 40 + x]) ctx.fillRect(x * 6, y * 6, 6, 6);
}

function imageToBitmap(img) {
  const tmp = document.createElement('canvas');
  const side = Math.min(360, Math.max(img.width, img.height));
  tmp.width = side; tmp.height = side;
  const ctx = tmp.getContext('2d');
  ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, side, side);
  const scale = side / Math.max(img.width, img.height);
  ctx.drawImage(img, 0, 0, img.width * scale, img.height * scale);
  const data = ctx.getImageData(0, 0, side, side).data;
  let lo = 255, hi = 0;
  for (let i = 0; i < data.length; i += 4) {
    const l = (data[i] + data[i+1] + data[i+2]) / 3;
    if (l < lo) lo = l; if (l > hi) hi = l;
  }
  const th = lo + (hi - lo) * 0.5;
  let minX = side, minY = side, maxX = -1, maxY = -1;
  for (let y = 0; y < side; y++) for (let x = 0; x < side; x++) {
    const i = (y * side + x) * 4;
    const l = (data[i] + data[i+1] + data[i+2]) / 3;
    if (l < th) { if (x < minX) minX = x; if (x > maxX) maxX = x;
                  if (y < minY) minY = y; if (y > maxY) maxY = y; }
  }
  if (maxX < 0) return null;
  const w = maxX - minX + 1, h = maxY - minY + 1;
  const s = Math.min(side / w, side / h) * 0.86;
  const ox = (side - w * s) / 2 - minX * s;
  const oy = (side - h * s) / 2 - minY * s;
  const out = [];
  for (let y = 0; y < 40; y++) for (let x = 0; x < 40; x++) {
    const sx = Math.round((x + 1) / 40 * side - ox);
    const sy = Math.round((y + 1) / 40 * side - oy);
    let on = 0;
    if (sx >= 0 && sx < side && sy >= 0 && sy < side) {
      const i = (sy * side + sx) * 4;
      on = ((data[i] + data[i+1] + data[i+2]) / 3) < th ? 1 : 0;
    }
    out.push(on);
  }
  return out;
}

async function renderCandidates(results) {
  const box = $('#match-results');
  if (!results.length) { box.innerHTML = '<p class="muted">没有候选。</p>'; return; }
  box.innerHTML = results.map((c, i) => `
    <div class="cand"><div>${c.svg}</div>
      <div><b>${i + 1}. ${esc(c.char || c.key)}</b>
      <div class="muted">${esc(c.pinyin || '—')} · 字形编号 ${esc(c.glyph_id)} ·
      ${(c.eras || []).map(e => esc(e.name)).join(' / ') || '无演变索引'}</div></div>
      <div class="m">${(c.match * 100).toFixed(1)}%</div></div>`).join('');
}

function displayChar(ch) {
  if (!ch) return '□';
  const cp = ch.codePointAt(0) || 0;
  if ((cp >= 0xE000 && cp <= 0xF8FF) || cp > 0x323AF) return '□';
  return ch;
}

function targetGlyph(t) {
  if (!t) return '<div class="ch">?</div>';
  if (t.image) return `<img src="/image/${esc(t.image.split('/').pop())}" alt="目标字形">`;
  if (t.svg) return t.svg;
  return `<div class="ch">${esc(displayChar(t.char))}</div>`;
}

function renderCurve(a) {
  const dims = a.dimensions || [];
  const top = (a.candidates || []).slice(0, 3);
  // Deliberately small: this strip only exists to make the score shape legible
  // at a glance. The reasoning lives in the trace above it, not here.
  const W = 460, H = 104, L = 26, R = 34, T = 10, B = 20;
  const xs = dims.map((_, i) => L + i * (W - L - R) / Math.max(1, dims.length - 1));
  const y = v => T + (1 - v) * (H - T - B);
  const colors = ['#c8a152', '#8fb3a4', '#d98e6a'];
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="候选证据曲线">`;
  for (const t of [0, 50, 100]) {
    const yy = y(t / 100);
    svg += `<line x1="${L}" y1="${yy}" x2="${W - R}" y2="${yy}" stroke="#373128" stroke-width="1"/>`;
    svg += `<text x="${L - 5}" y="${yy + 3}" fill="#6f695e" font-size="8" text-anchor="end">${t}</text>`;
  }
  dims.forEach((d, i) => {
    svg += `<text x="${xs[i]}" y="${H - 6}" fill="#9b9386" font-size="9" text-anchor="middle">${esc(d.name)}</text>`;
  });
  top.forEach((c, ci) => {
    const pts = dims.map((d, i) => `${xs[i]},${y(c.scores[d.key] || 0)}`).join(' ');
    svg += `<polyline points="${pts}" fill="none" stroke="${colors[ci]}" stroke-width="1.6" opacity="0.95"/>`;
    dims.forEach((d, i) => {
      const v = c.scores[d.key] || 0;
      svg += `<circle cx="${xs[i]}" cy="${y(v)}" r="2.2" fill="${colors[ci]}">
        <title>${esc(displayChar(c.char))} · ${esc(d.name)} ${(v * 100).toFixed(1)}</title></circle>`;
    });
    const last = dims[dims.length - 1];
    svg += `<text x="${xs[dims.length - 1] + 6}" y="${y(c.scores[last.key] || 0) + 3}"
      fill="${colors[ci]}" font-size="9">${esc(displayChar(c.char))}</text>`;
  });
  svg += '</svg>';
  $('#curve').innerHTML = svg;
  $('#curve-legend').innerHTML = top.map((c, i) =>
    `<span><i style="background:${colors[i]}"></i>${esc(displayChar(c.char))} · ${c.total.toFixed(1)} 分</span>`
  ).join('');
}

/* ---- 推演过程：先讲怎么推的，再看分 ---- */
function renderTrace(a) {
  const steps = a.trace || [];
  if (!steps.length) { $('#trace').innerHTML = '<p class="muted">没有推演记录。</p>'; return; }
  $('#trace').innerHTML = steps.map(s => `
    <div class="tr-step">
      <div class="tr-n">${s.n}</div>
      <div class="tr-body">
        <h4>${esc(s.title)}</h4>
        <p>${esc(s.detail)}</p>
        ${(s.items || []).length ? `<ul>${s.items.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
      </div>
    </div>`).join('');
}

/* ---- 骨片原图：整版释文 + 目标字框选 ---- */
async function renderFragment(a) {
  const panel = $('#frag-panel');
  const brief = (a.context || {}).fragment;
  if (!brief || !brief.id) { panel.hidden = true; return; }
  panel.hidden = false;
  $('#frag-meta').textContent = `${brief.id} · 全片 ${brief.n_chars} 字 · 未识 ${brief.n_unknown} 字 · 事类「${brief.topic || '未分類'}」`;
  const box = $('#frag-view');
  box.innerHTML = '<p class="muted">正在载入拓片…</p>';
  let fr;
  try { fr = await api('/api/fragment?id=' + encodeURIComponent(brief.id)); }
  catch (e) { box.innerHTML = `<p class="muted">拓片不可用：${esc(e.message)}</p>`; return; }
  if (fr.error) { box.innerHTML = `<p class="muted">${esc(fr.error)}</p>`; return; }

  const sid = (a.context.source_sentence || {}).id || '';
  const pos = (a.context.source_sentence || {}).pos;
  let target = null;
  for (const s of fr.sentences || []) if (s.id === sid) target = { box: (s.boxes || [])[pos], pos };
  const marks = [];
  for (const s of fr.sentences || []) {
    (s.boxes || []).forEach((b, i) => {
      if (!b) return;
      const isTarget = s.id === sid && i === pos;
      const unknown = (s.unknown || []).includes(i);
      marks.push(`<rect x="${b[0]}" y="${b[1]}" width="${b[2]}" height="${b[3]}"
        fill="${isTarget ? 'rgba(200,161,82,.30)' : 'none'}"
        stroke="${isTarget ? '#c8a152' : (unknown ? '#d98e6a' : '#8fb3a4')}"
        stroke-width="${isTarget ? 3 : 1.4}" opacity="${isTarget ? 1 : .55}"/>`);
    });
  }

  // 释文：把目标字在整版文本里标出来
  let flat = '', offset = null;
  for (const s of fr.sentences || []) {
    if (s.id === sid && pos != null) offset = flat.length + pos;
    flat += s.text || '';
  }
  const full = fr.text || flat;
  const shown = offset != null && offset < full.length
    ? `${esc(full.slice(0, offset))}<mark>${esc(full[offset])}</mark>${esc(full.slice(offset + 1))}`
    : esc(full);

  box.innerHTML = `
    <div class="frag-tools">
      <button class="frag-tab on" data-src="${esc(fr.url)}">拓片</button>
      ${fr.facsimile_url ? `<button class="frag-tab" data-src="${esc(fr.facsimile_url)}">摹本</button>` : ''}
    </div>
    <div class="frag-wrap">
      <img id="frag-img" alt="骨片 ${esc(fr.id)} 拓片" src="${esc(fr.url)}">
      <svg id="frag-marks" viewBox="0 0 1 1" preserveAspectRatio="none">${marks.join('')}</svg>
    </div>
    <div class="frag-side">
      <div id="frag-zoom" class="frag-zoom"></div>
      <div class="frag-note">金色框是本次推演的字位；橙色为该片其他未识字，青色为已识字。拓片／摹本同坐标，可切换对照。</div>
    </div>
    <div class="frag-text"><b>本片释文</b><div>${shown}</div></div>`;

  const img = $('#frag-img');
  const apply = () => {
    const nw = img.naturalWidth, nh = img.naturalHeight;
    const svg = $('#frag-marks');
    if (!nw || !nh || !svg) return;
    svg.setAttribute('viewBox', `0 0 ${nw} ${nh}`);
    svg.setAttribute('width', nw);
    svg.setAttribute('height', nh);
    if (target && target.box) {
      const [x, y, w, h] = target.box;
      const z = 128, sc = Math.min(z / w, z / h) * 0.62;
      const zoom = $('#frag-zoom');
      zoom.style.backgroundImage = `url("${fr.url}")`;
      zoom.style.backgroundSize = `${nw * sc}px ${nh * sc}px`;
      zoom.style.backgroundPosition = `${-(x + w / 2) * sc + z / 2}px ${-(y + h / 2) * sc + z / 2}px`;
    }
  };
  // naturalWidth is still 0 while the rubbing is being decoded, and in that
  // state `complete` can already be true — so gate on the real size, not on
  // `complete`, or the boxes are drawn into a 1x1 viewBox and vanish.
  if (img.naturalWidth) apply();
  else {
    img.addEventListener('load', apply, { once: true });
    if (img.decode) img.decode().then(apply).catch(() => {});
  }
  box.querySelectorAll('.frag-tab').forEach(btn => {
    btn.addEventListener('click', () => {
      box.querySelectorAll('.frag-tab').forEach(b => b.classList.remove('on'));
      btn.classList.add('on');
      img.src = btn.dataset.src;
      // Same coordinate space, but re-apply anyway so a differing image size
      // cannot leave the overlay stretched over the wrong pixels.
      img.addEventListener('load', apply, { once: true });
    });
  });
}

function renderCandidates(a) {
  const box = $('#decipher-cands');
  const dims = a.dimensions || [];
  // When a formula outranks the visible form, say so above the ranking instead
  // of letting a shape-mismatched leader look like a normal result.
  const check = (a.trace || []).find(s => (s.title || '').startsWith('核对'));
  const warn = check ? `<div class="shape-warn">${esc(check.detail)}</div>` : '';
  const rows = (a.candidates || []).map(c => {
    const bars = dims.map(d => {
      const v = c.scores[d.key] || 0;
      return `<div>${esc(d.name)} <em>${(v * 100).toFixed(0)}</em>
        <div class="track"><div class="fill" style="width:${Math.max(0, Math.min(100, v * 100))}%"></div></div></div>`;
    }).join('');
    const bronze = c.bronze_form
      ? `<div class="dec-bronze" title="金文形近度 ${(c.bronze_form.sim * 100).toFixed(0)} / 100">
           ${c.svg ? '' : ''}${c.bronze_form.svg}<span>金文 ${(c.bronze_form.sim * 100).toFixed(0)}</span></div>`
      : '<div class="dec-bronze" style="opacity:.35"><span>无金文</span></div>';
    return `<div class="dec-cand">
      <div class="dec-rank">${c.rank}</div>
      <div class="dec-glyph">${c.svg || `<div class="ch">${esc(displayChar(c.char))}</div>`}</div>
      ${bronze}
      <div class="dec-main">
        <div class="line"><b>${esc(displayChar(c.char))}</b>
          <span class="total">${c.total.toFixed(1)}</span>
          <span class="sub">${(c.reasons || []).slice(0, 1).map(esc).join('')}</span></div>
        ${c.filled_focus ? `<div class="dec-filled">填入本句：${esc(c.filled_focus)}</div>` : ''}
        <div class="sub">${(c.counter || []).slice(0, 1).map(esc).join('')}</div>
        <div class="mini-bars">${bars}</div>
      </div>
    </div>`;
  }).join('');
  box.innerHTML = warn + (rows || '<p class="muted">没有候选。</p>');
}

function evidenceList(items, empty = '暂无') {
  if (!items || !items.length) return `<div class="evidence-item">${empty}</div>`;
  return items.map(x => `<div class="evidence-item">${esc(x)}</div>`).join('');
}

function renderEvidence(a) {
  const top = (a.candidates || [])[0];
  if (!top) { $('#evidence').innerHTML = '<p class="muted">没有候选。</p>'; return; }
  const meta = top.meta || {};
  const oracle = meta.oracle || {};
  const bronze = meta.bronze || {};
  const ctx = (top.evidence && top.evidence.context) || [];
  const cl = (top.evidence && top.evidence.classic) || [];
  const gaps = [];
  for (const [k, name] of [['shape', '字形'], ['context', '辞例'], ['bronze', '金文'], ['literature', '文献']]) {
    if (!a.available || !a.available[k]) gaps.push(`${name}层未参与`);
  }
  gaps.push(...(top.counter || []));
  const ctxHtml = ctx.length ? ctx.map(s =>
    `<div class="evidence-item"><b>${esc(s.text)}</b>
      <div class="meta">${esc(s.rubbing || '')} · ${esc(s.category || '')} · ${esc(s.id)}</div></div>`
  ).join('') : '<div class="evidence-item">该候选在 OBIMD 辞例中没有检索到例句。</div>';
  const classicHtml = cl.length ? cl.map(s =>
    `<div class="evidence-item">${esc(s.text)}<div class="meta">${esc(s.book || '')}</div></div>`
  ).join('') : '<div class="evidence-item">传世文献中没有检索到用例。</div>';
  const pair = (top.bronze_form || top.svg)
    ? `<div class="glyph-pair">
        ${top.svg ? `<figure>${top.svg}<figcaption>候选字形</figcaption></figure>` : ''}
        ${top.bronze_form ? `<figure>${top.bronze_form.svg}
          <figcaption>金文形近 ${(top.bronze_form.sim * 100).toFixed(0)}</figcaption></figure>` : ''}
      </div>` : '';
  const bronzeHtml = (bronze.original_meaning || top.bronze_form)
    ? `<div class="evidence-item"><b>金文构意</b>${pair}
        <div>${esc(bronze.original_meaning || 'JieZi 暂无可读构意，仅有金文字形。')}</div>
        <div class="meta">${esc(bronze.structure || '')} · ${(bronze.components || []).map(x => esc(x.component)).join(' + ')}</div>
        <div class="meta">${esc(bronze.evolution || '')}</div></div>`
    : '<div class="evidence-item">JieZi 暂无该字的金文构意条目，EVOBC 中也未取到金文字形。</div>';
  const oracleHtml = oracle.original_meaning
    ? `<div class="evidence-item"><b>甲骨构意</b><div>${esc(oracle.original_meaning)}</div>
        <div class="meta">${esc(oracle.structure || '')} · ${(oracle.components || []).map(x => esc(x.component)).join(' + ')}</div></div>`
    : '';
  $('#evidence').innerHTML = `<div class="evidence-grid">
    <div class="evidence-block"><h3>支持证据</h3>${evidenceList(top.reasons, '暂无量化支持')}</div>
    <div class="evidence-block"><h3>反证与缺口</h3>${evidenceList(gaps, '暂无')}</div>
    <div class="evidence-block"><h3>辞例原文（OBIMD）</h3>${ctxHtml}</div>
    <div class="evidence-block"><h3>文献用例（传世文献）</h3>${classicHtml}</div>
    <div class="evidence-block" style="grid-column:1/-1"><h3>构意对照（JieZi）</h3>
      <div class="evidence-grid">${oracleHtml}${bronzeHtml}</div></div>
  </div>`;
}

function renderDecipher(a) {
  lastAnalysis = a;
  $('#decipher-empty').hidden = true;
  $('#decipher-result').hidden = false;
  const t = a.target || {};
  const title = t.kind === 'sentence'
    ? `辞例空缺 · 第 ${(t.pos ?? 0) + 1} 字`
    : (t.char || `未释读 ${t.key || ''}`);
  const sub = t.kind === 'sentence'
    ? `辞例 ${esc((a.context.source_sentence || {}).id || '')} · ${esc(t.category || '')}`
    : `${esc(t.key || '')} · ${esc(t.source || '')} ${esc(t.category || '')}`;
  $('#target-box').innerHTML = `
    <div class="target-glyph">${targetGlyph(t)}</div>
    <div><h3>${esc(title)}</h3><p>${sub}</p>
      ${t.focus ? `<p class="target-focus">${esc(t.focus)}</p>` : ''}
      <p>上下文：${a.context.left ? '左「' + esc(a.context.left) + '」' : '无左邻'}
        ${a.context.right ? '右「' + esc(a.context.right) + '」' : '无右邻'}</p>
      ${a.context.analog_count
        ? `<p class="muted">结构最相近的卜辞 ${a.context.analog_count} 条：${esc((a.context.analog || []).join('、'))}</p>`
        : ''}
      ${a.glyph_source ? `<p class="muted">字形来源：${esc(a.glyph_source)}</p>` : ''}</div>`;
  const cf = a.confidence || {};
  const dims = (cf.distinguishing || []).map(k => ({
    shape: '字形', context: '辞例', bronze: '金文', literature: '文献',
  })[k]).filter(Boolean);
  $('#confidence-box').innerHTML = `
    <div class="big">${Math.round((cf.score || 0) * 100)}<span style="font-size:14px;color:var(--muted)"> / 100</span></div>
    <div class="label">${esc(cf.label || '')}</div>
    <div class="bar"><i style="width:${Math.round((cf.score || 0) * 100)}%"></i></div>
    <p class="muted" style="margin:8px 0 0">领先第二名 ${Number(cf.margin || 0).toFixed(1)} 分 ·
      真正拉开差距的维度：${dims.length ? dims.join('、') : '无（各维度持平）'}</p>`;
  renderTrace(a);
  renderCurve(a);
  renderCandidates(a);
  renderEvidence(a);
  renderFragment(a);
  $('#llm-output').innerHTML = '';
}

async function runDecipher() {
  const key = pickedDecipher ? pickedDecipher.key : '';
  if (!key) return toast('请先点选一个未释读字形');
  const p = new URLSearchParams({key, left: $('#ctx-left').value.trim(),
    right: $('#ctx-right').value.trim(), limit: '5'});
  $('#decipher-status').textContent = '正在融合四层证据…';
  try {
    const a = await api('/api/decipher?' + p);
    if (a.error) throw new Error(a.error);
    renderDecipher(a);
    $('#decipher-status').textContent = '推演完成。结论是候选排序，不是释读定论。';
  } catch (e) { toast(e.message); $('#decipher-status').textContent = ''; }
}

async function runSentence() {
  const id = $('#sentence-select').value;
  const pos = $('#sentence-pos').value;
  if (!id) return toast('请先选择一条辞例');
  $('#decipher-status').textContent = '正在按辞例与三词搭配推演…';
  try {
    const a = await api('/api/decipher_sentence?id=' + encodeURIComponent(id) + '&pos=' + encodeURIComponent(pos) + '&limit=5');
    if (a.error) throw new Error(a.error);
    renderDecipher(a);
    $('#decipher-status').textContent =
      '推演完成。给出的是候选排序与证据缺口，不是释读定论。';
  } catch (e) { toast(e.message); $('#decipher-status').textContent = ''; }
}

function renderLLM(d) {
  const box = $('#llm-output');
  const mode = d.mode === 'llm' ? `模型评审 · ${esc(d.model || '')}` : '本地规则摘要（未调用模型）';
  const why = (d.why || []).map(x => `<li>${esc(x)}</li>`).join('');
  const counter = (d.counter_evidence || []).map(x => `<li>${esc(x)}</li>`).join('');
  const next = (d.next_checks || []).map(x => `<li>${esc(x)}</li>`).join('');
  box.innerHTML = `<div class="llm-card">
    <div class="verdict">${esc(d.verdict || '证据不足')} · ${esc(displayChar(d.top_candidate || ''))}</div>
    <p>${mode}${d.confidence !== undefined ? ' · 置信度 ' + Math.round(Number(d.confidence) * 100) + '%' : ''}</p>
    ${why ? `<ul>${why}</ul>` : ''}
    ${counter ? `<p class="warn" style="margin-top:8px">反证</p><ul>${counter}</ul>` : ''}
    ${next ? `<p style="margin-top:8px">下一步核查</p><ul>${next}</ul>` : ''}
    ${d.caution ? `<p>${esc(d.caution)}</p>` : ''}
    ${d.error ? `<p class="warn">${esc(d.error)}</p>` : ''}
    ${d.hint ? `<p class="muted">${esc(d.hint)}</p>` : ''}
  </div>`;
}

async function runLLM() {
  if (!lastAnalysis) return toast('请先做一次推演');
  $('#llm-output').innerHTML = '<div class="evidence-item">正在审查证据…</div>';
  try {
    const d = await api('/api/llm_review', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({analysis: lastAnalysis})
    });
    renderLLM(d);
  } catch (e) {
    $('#llm-output').innerHTML = `<div class="evidence-item">调用失败：${esc(e.message)}</div>`;
  }
}

async function loadLLMStatus() {
  try {
    const s = await api('/api/llm_status');
    $('#llm-status').textContent = s.configured
      ? `${s.provider_name || ''} · ${s.model}` : '本地模式 · 未配置模型接口';
  } catch (e) { /* semantic layer may be absent */ }
}

/* ---- 模型接口设置：厂商目录由后端给出，前端只负责渲染与提交 ---- */
let llmProviders = [];
let llmConfig = null;

const KEY_HINT = {
  ollama: '本地 Ollama 不需要 key，只要 ollama serve 在跑。',
  lmstudio: 'LM Studio 不需要 key，开启 Local Server 即可。',
  vllm: '自建兼容端点通常不需要 key；内网网关要求鉴权时再填。',
};

function providerById(id) {
  return llmProviders.find(p => p.id === id) || {};
}

function renderProviderSelect() {
  const sel = $('#llm-provider');
  sel.innerHTML = '';
  const groups = ['国内', '国际', '本地'];
  groups.forEach(g => {
    const items = llmProviders.filter(p => p.group === g);
    if (!items.length) return;
    const og = document.createElement('optgroup');
    og.label = g;
    items.forEach(p => {
      const o = el('option', '', esc(p.name));
      o.value = p.id;
      og.appendChild(o);
    });
    sel.appendChild(og);
  });
}

function syncProviderMeta(pid, keepValues) {
  const p = providerById(pid) || {};
  const stored = (llmConfig && llmConfig.stored_providers) || [];
  if (!keepValues) {
    $('#llm-base').value = p.base || '';
    const memo = (llmConfig && llmConfig.model_memo) || {};
    $('#llm-model').value = memo[pid] || (p.models && p.models[0]) || '';
  }
  const dl = $('#llm-model-list');
  dl.innerHTML = '';
  (p.models || []).forEach(m => {
    const o = document.createElement('option'); o.value = m; dl.appendChild(o);
  });
  // 这个厂商是否已经存过 key：有就提示，不要求重填
  const hasStored = stored.includes(pid);
  const keyInput = $('#llm-key');
  keyInput.value = '';
  if (p.needs_key === false) {
    keyInput.placeholder = KEY_HINT[pid] || '该服务商不需要 API Key';
    keyInput.disabled = true;
  } else if (p.env_ready) {
    keyInput.placeholder = `已从环境变量 ${p.env} 读取`;
    keyInput.disabled = false;
  } else if (hasStored) {
    keyInput.placeholder = '已保存，留空表示不修改';
    keyInput.disabled = false;
  } else {
    keyInput.placeholder = '粘贴 API Key';
    keyInput.disabled = false;
  }
  const note = [];
  note.push(`<span class="tag">${esc(p.kind || '')}</span>${esc(p.name || '')}`);
  if (p.note) note.push(esc(p.note));
  if (p.key_url) note.push(`<a href="${esc(p.key_url)}" target="_blank" rel="noopener">申请 Key ↗</a>`);
  if (p.env) note.push(`也可设环境变量 <code>${esc(p.env)}</code>，那样无需写进配置文件。`);
  $('#llm-cfg-note').innerHTML = note.join('<br>');
}

function collectLLMForm() {
  const cfg = {
    provider: $('#llm-provider').value,
    model: $('#llm-model').value.trim(),
    base_url: $('#llm-base').value.trim(),
    temperature: parseFloat($('#llm-temp').value),
    timeout: parseInt($('#llm-timeout').value, 10),
  };
  const key = $('#llm-key').value.trim();
  if (key) cfg.api_key = key;
  if (!Number.isFinite(cfg.temperature)) delete cfg.temperature;
  if (!Number.isFinite(cfg.timeout)) delete cfg.timeout;
  return cfg;
}

function cfgMsg(html, cls) {
  const box = $('#llm-cfg-msg');
  box.hidden = false;
  box.className = 'cfg-msg ' + (cls || '');
  box.innerHTML = html;
}

function fillLLMForm(cfg) {
  llmConfig = cfg;
  if (!$('#llm-provider').options.length) renderProviderSelect();
  $('#llm-provider').value = cfg.provider;
  $('#llm-temp').value = cfg.temperature;
  $('#llm-timeout').value = cfg.timeout;
  $('#llm-base').value = cfg.base_url || '';
  $('#llm-model').value = cfg.model || '';
  const dl = $('#llm-model-list');
  dl.innerHTML = '';
  ((providerById(cfg.provider) || {}).models || []).forEach(m => {
    const o = document.createElement('option'); o.value = m; dl.appendChild(o);
  });
  syncProviderMeta(cfg.provider, true);
  if (cfg.has_key) {
    const src = cfg.key_from_env ? `环境变量 ${esc(cfg.env)}` : `已保存 ${esc(cfg.key_masked)}`;
    cfgMsg(`当前 key 来源：${src}`, 'ok');
  } else {
    $('#llm-cfg-msg').hidden = true;
  }
}

async function loadLLMConfig() {
  const [cat, cfg] = await Promise.all([
    api('/api/llm_providers'), api('/api/llm_config'),
  ]);
  llmProviders = cat.providers || [];
  renderProviderSelect();
  fillLLMForm(cfg);
}

async function saveLLMConfig() {
  const cfg = collectLLMForm();
  if (!cfg.model) return cfgMsg('请填写模型名。', 'bad');
  cfgMsg('保存中…', 'busy');
  try {
    const d = await api('/api/llm_config', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(cfg),
    });
    fillLLMForm(d.config);
    cfgMsg('已保存到 data/llm_config.json。建议点「测试连接」确认可用。', 'ok');
    loadLLMStatus();
  } catch (e) { cfgMsg('保存失败：' + esc(e.message), 'bad'); }
}

async function testLLMConfig() {
  const cfg = collectLLMForm();
  if (!cfg.model) return cfgMsg('请填写模型名。', 'bad');
  cfgMsg('正在向模型发一个最小请求…', 'busy');
  $('#llm-test').disabled = true;
  try {
    const r = await api('/api/llm_test', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config: cfg }),
    });
    if (r.ok) {
      const u = r.usage || {};
      const tok = u.total_tokens || u.totalTokenCount || '';
      cfgMsg(`连通。${esc(r.provider_name || '')} · ${esc(r.model)} · `
        + `${r.latency_ms}ms${tok ? ' · ' + tok + ' tokens' : ''}`
        + `<br>模型回复：${esc(r.reply || '（空）')}`, 'ok');
    } else {
      cfgMsg(`失败：${esc(r.error || '未知错误')}`
        + (r.status ? `（HTTP ${r.status}）` : ''), 'bad');
    }
  } catch (e) {
    cfgMsg('测试失败：' + esc(e.message), 'bad');
  } finally { $('#llm-test').disabled = false; }
}

async function fetchLLMModels() {
  const cfg = collectLLMForm();
  cfgMsg('正在拉取可用模型…', 'busy');
  try {
    const r = await api('/api/llm_models', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ config: cfg }),
    });
    if (r.error && !(r.models || []).length) return cfgMsg('拉取失败：' + esc(r.error), 'bad');
    const ms = r.models || [];
    const dl = $('#llm-model-list');
    dl.innerHTML = '';
    ms.forEach(m => { const o = document.createElement('option'); o.value = m; dl.appendChild(o); });
    cfgMsg(`拉到 ${ms.length} 个可用模型，点模型输入框可直接选。`, 'ok');
  } catch (e) { cfgMsg('拉取失败：' + esc(e.message), 'bad'); }
}

async function clearLLMKey() {
  try {
    const d = await api('/api/llm_config', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ provider: $('#llm-provider').value, clear_key: true }),
    });
    fillLLMForm(d.config);
    cfgMsg('已清除该厂商保存的 key。', 'ok');
    loadLLMStatus();
  } catch (e) { cfgMsg('清除失败：' + esc(e.message), 'bad'); }
}

function bindLLMConfig() {
  const goto = $('#llm-goto-cfg');
  if (goto) {
    goto.onclick = () => {
      document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
      document.querySelectorAll('.view').forEach(x => x.classList.remove('active'));
      const t = document.querySelector('.tab[data-tab="api"]');
      if (t) t.classList.add('active');
      const v = $('#tab-api');
      if (v) v.classList.add('active');
      openApiTab();
      if (v) v.scrollIntoView({ block: 'start' });
    };
  }
  if (!$('#llm-save')) return;
  $('#llm-provider').onchange = (e) => {
    $('#llm-cfg-msg').hidden = true;
    syncProviderMeta(e.target.value, false);
  };
  $('#llm-key-eye').onclick = () => {
    const i = $('#llm-key');
    const shown = i.type === 'text';
    i.type = shown ? 'password' : 'text';
    $('#llm-key-eye').textContent = shown ? '显示' : '隐藏';
  };
  $('#llm-save').onclick = saveLLMConfig;
  $('#llm-test').onclick = testLLMConfig;
  $('#llm-fetch').onclick = fetchLLMModels;
  $('#llm-clear').onclick = clearLLMKey;
}

async function openApiTab() {
  const st = $('#llm-api-status');
  if (!llmProviders.length) {
    try { await loadLLMConfig(); }
    catch (e) { if (st) st.textContent = '读取厂商目录失败：' + e.message; return; }
  }
  try {
    const s = await api('/api/llm_status');
    if (st) st.textContent = s.configured
      ? `当前：${s.provider_name} · ${s.model}` : '当前：未配置（本地模式）';
  } catch (e) { /* ignore */ }
}

function bind() {
  document.querySelectorAll('.tab').forEach(t => t.onclick = () => {
    document.querySelectorAll('.tab').forEach(x => x.classList.remove('active'));
    document.querySelectorAll('.view').forEach(x => x.classList.remove('active'));
    t.classList.add('active'); $('#tab-' + t.dataset.tab).classList.add('active');
    if (t.dataset.tab === 'decipher') loadLLMStatus();
    if (t.dataset.tab === 'api') openApiTab();
  });
  let timer;
  const debounce = () => { clearTimeout(timer); timer = setTimeout(runSearch, 200); };
  ['q','status','limit','only-note'].forEach(id => $('#' + id).addEventListener('input', debounce));
  ['min-strokes','min-components','max-symmetry'].forEach(id => $('#' + id).addEventListener('input', () => {
    const v = $('#' + id).value;
    $('#v-' + id).textContent = id === 'max-symmetry' ? (Number(v)/10).toFixed(1) : v;
    debounce();
  }));
  $('#reset').onclick = () => {
    $('#q').value = ''; $('#status').value = 'all'; $('#min-strokes').value = 0;
    $('#min-components').value = 1; $('#max-symmetry').value = 10;
    $('#only-note').checked = false;
    ['min-strokes','min-components','max-symmetry'].forEach(id => {
      const v = $('#' + id).value;
      $('#v-' + id).textContent = id === 'max-symmetry' ? (Number(v)/10).toFixed(1) : v;
    });
    runSearch();
  };
  $('#file').onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    const url = URL.createObjectURL(f);
    const img = new Image();
    img.onload = () => {
      const b = imageToBitmap(img);
      if (!b) return toast('没有检测到字形');
      userBitmap = b; pickedSample = null; showBitmap(b);
      document.querySelectorAll('#sample-picker .gp').forEach(c => c.classList.remove('on'));
      $('#sample-picked').textContent = '使用上传图片';
      toast('已归一化，点击「开始比对」查找候选');
    };
    img.src = url;
  };
  $('#run-match').onclick = async () => {
    const key = pickedSample ? pickedSample.key : '';
    try {
      if (key) {
        const d = await api('/api/candidates?key=' + encodeURIComponent(key) + '&limit=10');
        await renderCandidates(d.results);
      } else if (userBitmap) {
        const d = await api('/api/analyze_bitmap', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({bitmap: userBitmap, limit: 10})
        });
        await renderCandidates(d.results);
      } else {
        toast('请先上传图片，或点选一个未释读样本');
      }
    } catch (err) { toast(err.message); }
  };

  document.querySelectorAll('.segbtn').forEach(b => b.onclick = () => {
    document.querySelectorAll('.segbtn').forEach(x => x.classList.remove('active'));
    b.classList.add('active');
    const mode = b.dataset.mode;
    $('#mode-image').hidden = mode !== 'image';
    $('#mode-sentence').hidden = mode !== 'sentence';
  });
  $('#sentence-select').onchange = () => {
    const s = sentenceList.find(x => x.id === $('#sentence-select').value);
    if (!s) return;
    $('#sentence-preview').textContent = s.text;
    const sel = $('#sentence-pos');
    sel.innerHTML = '';
    (s.unknown || []).forEach((p, i) => {
      const raw = (s.tokens || [])[p];
      const shown = raw ? displayChar(raw) : '□';
      const o = el('option', '', `第 ${p + 1} 字 · 当前 ${shown}`);
      o.value = p; if (i === 0) o.selected = true; sel.appendChild(o);
    });
  };
  $('#run-decipher').onclick = runDecipher;
  $('#run-sentence').onclick = runSentence;
  $('#run-llm').onclick = runLLM;
  bindLLMConfig();
}

(async () => {
  bind();
  await Promise.all([initStats(), loadSources(), loadUnknownSamples(),
                     loadSentenceList(), loadLLMStatus()]);
  await runSearch();
})().catch(e => toast(e.message));
