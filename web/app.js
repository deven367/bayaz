// Bayāz · بیاض — a quiet reading room for Urdu, Hindi and Sufi–Bhakti poetry.
// Vanilla ES module. All API/user text reaches the DOM through textContent
// (via el()); innerHTML is never used with data.

/* ========================================================================
   Config & tiny utilities
   ======================================================================== */

const API_BASE = (() => {
  const meta = document.querySelector('meta[name="bayaz-api"]')?.content?.trim();
  let stored = '';
  try { stored = localStorage.getItem('bayaz.apiBase') || ''; } catch { /* private mode */ }
  return (meta || stored || '').replace(/\/+$/, '');
})();

const $main = () => document.getElementById('main');

const store = {
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* ignore */ } },
};

/**
 * Build a DOM element. Strings become text nodes (never parsed as HTML).
 * attrs: class, text, dataset, on<Event> handlers, boolean props, other attributes.
 */
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = String(value);
    else if (key === 'dataset') Object.assign(node.dataset, value);
    else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === 'value' || key === 'checked' || key === 'selected' || key === 'disabled' || key === 'required') node[key] = value;
    else node.setAttribute(key, value === true ? '' : String(value));
  }
  append(node, children);
  return node;
}

function append(node, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false || child === '') continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** Only http(s) URLs are ever placed into href attributes. */
function safeUrl(raw) {
  if (!raw) return null;
  try {
    const u = new URL(String(raw), location.href);
    return u.protocol === 'http:' || u.protocol === 'https:' ? u.href : null;
  } catch { return null; }
}

function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

function asLines(x) {
  if (!x) return [];
  if (Array.isArray(x)) return x.map((s) => String(s ?? '')).filter((s) => s.trim() !== '');
  return String(x).split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
}

function titleCase(s) {
  return String(s || '').replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

function fmtDate(iso, opts = { day: 'numeric', month: 'short', year: 'numeric' }) {
  if (!iso) return '';
  // Date-only strings ("2026-12-11") are calendar days: read them as local, not UTC.
  const dateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso));
  const d = dateOnly ? new Date(Number(dateOnly[1]), Number(dateOnly[2]) - 1, Number(dateOnly[3])) : new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString(undefined, opts);
}

function daysSince(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return Math.max(0, Math.round((Date.now() - d.getTime()) / 86400000));
}

/* ---------- Timestamps ---------------------------------------------- */

/** "14:20" · "1:02:03" · "14m20s" · "1h2m3s" · "860" → seconds (or null). */
function parseTimestamp(input) {
  if (input === null || input === undefined || input === '') return null;
  if (typeof input === 'number') return Number.isFinite(input) ? Math.max(0, Math.round(input)) : null;
  const s = String(input).trim().toLowerCase();
  if (/^\d+$/.test(s)) return Number(s);
  if (/^\d+(:[0-5]?\d){1,2}(\.\d{1,3})?$/.test(s)) return s.split(':').map(Number).reduce((acc, n) => acc * 60 + n, 0);
  const m = s.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/);
  if (m && (m[1] || m[2] || m[3])) return (Number(m[1] || 0) * 3600) + (Number(m[2] || 0) * 60) + Number(m[3] || 0);
  return null;
}

function fmtSeconds(total) {
  if (total === null || total === undefined || !Number.isFinite(total)) return '';
  const s = Math.max(0, Math.round(total));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const pad = (n) => String(n).padStart(2, '0');
  return h ? `${h}:${pad(m)}:${pad(sec)}` : `${m}:${pad(sec)}`;
}

function recordingSeconds(r) {
  for (const key of ['timestamp_seconds', 'start_seconds', 'seconds', 't']) {
    if (Number.isFinite(r?.[key])) return r[key];
  }
  if (Number.isFinite(r?.start_ms)) return r.start_ms / 1000;
  return parseTimestamp(r?.timestamp ?? r?.timestamp_label);
}

/** Prefer a server-built deep link; otherwise add t= for YouTube or a media fragment. */
function timestampedUrl(r) {
  const ready = safeUrl(r?.timestamped_url || r?.deep_link || r?.url_at || r?.link);
  if (ready) return ready;
  const base = safeUrl(r?.url);
  if (!base) return null;
  const secs = recordingSeconds(r);
  if (!secs) return base;
  const u = new URL(base);
  const host = u.hostname.replace(/^www\.|^m\./, '');
  if (host === 'youtube.com' || host === 'youtu.be' || host === 'music.youtube.com') {
    u.searchParams.set('t', `${Math.floor(secs)}s`);
  } else if (!u.hash) {
    u.hash = `t=${Math.round(secs)}`;
  }
  return u.href;
}

/* ========================================================================
   API
   ======================================================================== */

async function api(path, { method = 'GET', body } = {}) {
  const opts = { method, headers: { Accept: 'application/json' } };
  if (body !== undefined) {
    opts.headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(`${API_BASE}/api${path}`, opts);
  } catch {
    throw new Error('The notebook’s server could not be reached.');
  }
  const text = await res.text();
  let data = null;
  if (text) { try { data = JSON.parse(text); } catch { data = text; } }
  if (!res.ok) {
    let detail = data && typeof data === 'object' ? data.detail ?? data.error ?? data.message : data;
    if (Array.isArray(detail)) detail = detail.map((d) => [(d.loc || []).slice(1).join('.'), d.msg].filter(Boolean).join(': ')).join('; ');
    else if (detail && typeof detail === 'object') detail = JSON.stringify(detail);
    const err = new Error(detail ? String(detail) : `${res.status} ${res.statusText}`);
    err.status = res.status;
    throw err;
  }
  return data;
}

function compact(obj) {
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    if (v === null || v === undefined) continue;
    if (typeof v === 'string' && v.trim() === '') continue;
    if (Array.isArray(v) && v.length === 0) continue;
    out[k] = typeof v === 'string' ? v.trim() : v;
  }
  return out;
}

const cache = { motifs: null, poets: null };
async function loadMotifs(force = false) {
  if (!cache.motifs || force) cache.motifs = (await api('/motifs'))?.items ?? [];
  return cache.motifs;
}
async function loadPoets(force = false) {
  if (!cache.poets || force) cache.poets = (await api('/poets'))?.items ?? [];
  return cache.poets;
}

/* ========================================================================
   Domain helpers (defensive: tolerate slightly different field shapes)
   ======================================================================== */

const STATUS_RANK = { accepted: 0, supported: 1, traditional: 2, suggested: 3, disputed: 4 };

function primaryClaim(v) {
  const claims = Array.isArray(v?.claims) ? v.claims : [];
  return claims.filter((c) => c.relation !== 'excerpt' && c.status !== 'rejected').sort((a, b) => (STATUS_RANK[a.status] ?? 9) - (STATUS_RANK[b.status] ?? 9))[0] || null;
}

function poetOf(v) {
  const p = v?.poet_name || v?.poet?.name || v?.work?.poet_name || v?.work?.poet?.name;
  return p || primaryClaim(v)?.person_name || primaryClaim(v)?.person?.name || '';
}

function attributionOf(v) {
  return v?.attribution_status || primaryClaim(v)?.status || '';
}

function preferredReading(v) {
  const rs = Array.isArray(v?.readings) ? v.readings : [];
  return rs.find((r) => r.id === v.preferred_reading_id) || rs.find((r) => r.is_preferred) || rs[0] || null;
}

const READING_LABEL = { performed: 'As sung', sung: 'As sung', published: 'As published', remembered: 'As remembered' };
function readingLabel(r, all = []) {
  const base = READING_LABEL[r?.kind] || titleCase(r?.kind || 'Reading');
  const sameKind = all.filter((x) => x.kind === r.kind).length > 1;
  return sameKind && r.source_label ? `${base} · ${r.source_label}` : base;
}

const ROLE_LABEL = {
  matla: 'Opening couplet', maqta: 'Closing couplet', 'husn-e-matla': 'Second opening couplet',
  husn_e_matla: 'Second opening couplet', sher: 'Couplet', fard: 'Standalone couplet',
  body: 'Verse', girah: 'Inserted verse', stage_addition: 'Stage addition',
};
const roleLabel = (role) => (role ? ROLE_LABEL[role] || titleCase(role) : '');

function normKind(k) {
  const key = String(k || '').toLowerCase();
  if (['literal', 'lafzi'].includes(key)) return 'literal';
  if (['haqiqi', 'sufi', 'ishq-e-haqiqi', 'mystical', 'spiritual'].includes(key)) return 'haqiqi';
  if (['majazi', 'romantic', 'ishq-e-majazi'].includes(key)) return 'majazi';
  if (['personal', 'note', 'reflection'].includes(key)) return 'personal';
  return 'other';
}

function motifSlug(m) { return typeof m === 'string' ? m.replace(/^#/, '') : m?.slug || ''; }
const MOTIF_MEANINGS = new Map([
  ['dair-o-haram', 'Temple and sanctuary'], ['fana', 'Dissolution of the self'],
  ['aaina', 'Mirror'], ['rind-waiz', 'Drinker and preacher'], ['safar', 'Journey'],
  ['dard', 'Pain'], ['sangat', 'Companionship'], ['chadar', 'Cloth'],
]);
function motifLabel(m) {
  const slug = motifSlug(m);
  const meaning = MOTIF_MEANINGS.get(slug);
  return meaning ? `${meaning} · ${slug}` : m?.label || slug;
}

/** Lines of one script from a reading: `<script>_lines` arrays, else the server's `lines: [{ script, text }]`. */
const SCRIPT_KEYS = { roman: 'roman_lines', ur: 'urdu_lines', hi: 'hindi_lines' };
function linesOf(r, script) {
  const direct = asLines(r?.[SCRIPT_KEYS[script]]);
  if (direct.length) return direct;
  if (!Array.isArray(r?.lines)) return [];
  return r.lines
    .filter((l) => l && l.script === script)
    .sort((a, b) => (a.line_no ?? 0) - (b.line_no ?? 0))
    .map((l) => String(l.text ?? ''))
    .filter((t) => t.trim() !== '');
}

function summaryLines(s) {
  const pr = preferredReading(s);
  const pick = (script) => (linesOf(s, script).length ? linesOf(s, script) : linesOf(pr, script));
  const roman = pick('roman'), urdu = pick('ur'), hindi = pick('hi');
  return {
    roman: s?.roman_first_line || roman[0] || s?.roman_text || '',
    urdu: s?.urdu_first_line || urdu[0] || '',
    hindi: s?.hindi_first_line || hindi[0] || '',
  };
}

function reasonText(reason, verse) {
  if (reason && typeof reason === 'object') {
    if (reason.text || reason.label) return reason.text || reason.label;
    const d = reason.days_since ?? reason.days ?? daysSince(reason.last_visited_at);
    if (d !== null && d !== undefined) return d === 0 ? 'Returning today' : `Returning after ${d} day${d === 1 ? '' : 's'}`;
    reason = reason.kind;
  }
  if (typeof reason === 'string' && /\s/.test(reason.trim())) return reason.trim();
  const code = String(reason || '').toLowerCase();
  if (['new', 'fresh', 'unvisited', 'never_visited'].includes(code)) return 'A page you haven’t opened yet';
  const d = daysSince(verse?.last_visited_at);
  if (d !== null && ['resurface', 'resurfaced', 'return', 'returning', 'spaced', ''].includes(code)) {
    return d === 0 ? 'Returning today' : `Returning after ${d} day${d === 1 ? '' : 's'}`;
  }
  if (['dil', 'loved', 'heart'].includes(code)) return 'One your heart kept';
  return 'Today’s page';
}

/* ---------- Word-level diff between readings ------------------------- */

const normWord = (w) => w.normalize('NFKD')
  .replace(/[̀-ًͯ-ٰٟۖ-ۭ]/g, '')
  .replace(/\u093C/g, '') // Devanagari nukta: ज़ ≈ ज
  .replace(/[^\p{L}\p{M}\p{N}]/gu, '') // keep Devanagari matras — का ≠ की
  .toLowerCase();

/** Returns [{ word, changed }] for `line` compared against `other` (LCS on words). */
function diffWords(line, other) {
  const a = String(line || '').split(/\s+/).filter(Boolean);
  const b = String(other || '').split(/\s+/).filter(Boolean);
  const na = a.map(normWord), nb = b.map(normWord);
  const dp = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      dp[i][j] = na[i] === nb[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const out = [];
  let i = 0, j = 0;
  while (i < a.length) {
    if (j < b.length && na[i] === nb[j]) { out.push({ word: a[i], changed: false }); i++; j++; }
    else if (j < b.length && dp[i][j + 1] > dp[i + 1][j]) { j++; }
    else { out.push({ word: a[i], changed: true }); i++; }
  }
  return out;
}

function lineNodes(line, other) {
  if (other === undefined) return [line];
  const words = diffWords(line, other);
  const nodes = [];
  words.forEach((w, idx) => {
    if (idx) nodes.push(' ');
    nodes.push(w.changed ? el('mark', { class: 'diff', text: w.word }) : w.word);
  });
  return nodes;
}

/* ========================================================================
   Shared UI pieces
   ======================================================================== */

function toast(message, { error = false } = {}) {
  const t = document.getElementById('toast');
  if (!t) return;
  t.textContent = message;
  t.classList.toggle('error', error);
  t.classList.add('show');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove('show'), error ? 4200 : 2600);
}

function loading(text = 'Turning the page…') {
  return el('p', { class: 'quiet-state', text });
}

function errorState(err, retry) {
  return el('div', { class: 'error-state' },
    el('p', { text: 'This page could not be opened just now.' }),
    el('p', { class: 'detail', text: err?.message || String(err) }),
    retry ? el('button', { class: 'btn', type: 'button', onclick: retry, text: 'Try again' }) : null,
  );
}

function statusBadge(status) {
  if (!status) return null;
  return el('span', { class: `badge ${status}`, title: `Attribution ${status}`, text: status });
}

/** Always show Urdu when it is the only available script. */
function scriptLines({ hindi, roman, urdu }) {
  return [
    hindi ? el('span', { class: 'hindi', lang: 'hi', text: hindi }) : null,
    roman ? el('span', { class: 'roman', text: roman }) : null,
    urdu ? el('span', { class: `urdu${hindi || roman ? ' optional-urdu' : ''}`, lang: 'ur', dir: 'rtl', text: urdu }) : null,
  ];
}

function headword(lx) {
  return scriptLines({ hindi: lx.headword_hi, roman: lx.headword_roman || lx.surface || lx.surface_form, urdu: lx.headword_ur });
}

function couplet(reading, { against = null } = {}) {
  if (!reading) return el('p', { class: 'couplet-empty', text: 'No reading recorded for this verse yet.' });
  const block = (script, name, lang, optional = false) => {
    const lines = linesOf(reading, script);
    if (!lines.length) return null;
    const other = against ? linesOf(against, script) : [];
    return el('div', {
      class: `${name}-block ${name}${optional ? ' optional-urdu' : ''}`, lang, dir: script === 'ur' ? 'rtl' : 'ltr',
    }, lines.map((line, i) => el('span', { class: 'misra' },
      lineNodes(line, other.length ? (other[i] ?? '') : undefined))));
  };
  const hindi = block('hi', 'hindi', 'hi');
  const roman = block('roman', 'roman', linesOf(reading, 'ur').length ? 'ur-Latn' : 'hi-Latn');
  return el('div', { class: 'couplet' },
    hindi, roman, block('ur', 'urdu', 'ur', Boolean(hindi || roman)));
}

function readingViewer(verse) {
  const readings = Array.isArray(verse.readings) ? verse.readings : [];
  const preferred = preferredReading(verse);
  let current = preferred;
  const holder = el('div');
  const bar = el('div', { class: 'reading-bar' });
  const note = el('p', { class: 'diff-note' });

  const render = () => {
    let against = null;
    if (readings.length > 1 && current) {
      against = current === preferred ? readings.find((r) => r !== preferred) : preferred;
    }
    holder.replaceChildren(couplet(current, { against }));
    note.replaceChildren();
    if (against) {
      append(note, ['Words marked ', el('mark', { class: 'diff', text: 'like this' }), ` differ from “${readingLabel(against, readings)}”.`]);
      if (current?.source_label) append(note, [' Source: ', current.source_label, '.']);
    }
    seg?.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(Number(b.dataset.idx) === readings.indexOf(current))));
  };

  let seg = null;
  if (readings.length > 1) {
    seg = el('div', { class: 'segmented', role: 'group', 'aria-label': 'Choose a reading' },
      readings.map((r, idx) => el('button', {
        type: 'button', dataset: { idx: String(idx) }, 'aria-pressed': 'false',
        title: r.source_label || '', onclick: () => { current = r; render(); },
      }, readingLabel(r, readings))));
    bar.append(seg);
  }
  render();
  return el('div', {}, holder, bar.childElementCount ? bar : null, readings.length > 1 ? note : null);
}

/** Lughat pills that reveal gloss inline. */
function lughatPills(lexemes) {
  const items = Array.isArray(lexemes) ? lexemes : [];
  if (!items.length) return el('p', { class: 'empty-line', text: 'No glossary entries for this verse yet.' });
  const glossSlot = el('div');
  let openId = null;
  const pills = el('div', { class: 'pills' });
  items.forEach((lx, idx) => {
    const id = lx.id ?? idx;
    const btn = el('button', {
      type: 'button', class: 'pill', 'aria-expanded': 'false',
      onclick: () => {
        const opening = openId !== id;
        pills.querySelectorAll('.pill').forEach((p) => p.setAttribute('aria-expanded', 'false'));
        openId = opening ? id : null;
        if (opening) { btn.setAttribute('aria-expanded', 'true'); glossSlot.replaceChildren(glossCard(lx)); }
        else glossSlot.replaceChildren();
      },
    }, headword(lx));
    pills.append(btn);
  });
  const wrap = el('div', { class: 'lughat-pills' }, pills, glossSlot);
  wrap.dataset.closable = 'gloss';
  wrap.closeGloss = () => { openId = null; glossSlot.replaceChildren(); pills.querySelectorAll('.pill').forEach((p) => p.setAttribute('aria-expanded', 'false')); };
  return wrap;
}

function glossCard(lx) {
  const rows = [
    ['Origin', lx.origin],
    ['Root', lx.root],
    ['Meaning', lx.gloss],
    ['In poetry', lx.resonance],
    ['As it appears', lx.surface || lx.surface_form],
  ].filter(([, v]) => v);
  return el('div', { class: 'gloss', role: 'region', 'aria-label': `Gloss for ${lx.headword_roman || ''}` },
    el('div', { class: 'gloss-head' }, headword(lx)),
    rows.length ? el('dl', {}, rows.map(([k, v]) => [el('dt', { text: k }), el('dd', { text: v })])) : el('p', { class: 'empty-line', text: 'No gloss written yet.' }));
}

/** Recordings list; each opens the timestamped URL in a new tab. */
function listenList(recordings) {
  const items = Array.isArray(recordings) ? recordings : [];
  return el('ul', { class: 'listen-list' }, items.map((r) => {
    const href = timestampedUrl(r);
    const secs = recordingSeconds(r);
    const role = r.role || r.occurrence_role;
    const inner = [
      el('span', { class: 'play', 'aria-hidden': 'true', text: '▸' }),
      el('span', { class: 'performer', text: r.performer || r.performer_name || 'Unknown performer' }),
      el('span', { class: 'rec-title', text: r.title || '' }),
      role && role !== 'base' ? el('span', { class: `badge role-${role}`, text: roleLabel(role) }) : null,
      secs !== null && secs !== undefined ? el('span', { class: 'ts', text: r.timestamp_label || fmtSeconds(secs) }) : null,
      r.note ? el('span', { class: 'note', text: r.note }) : null,
    ];
    return el('li', { class: 'listen-item' }, href
      ? el('a', { href, target: '_blank', rel: 'noopener noreferrer', title: 'Opens at the timestamp in a new tab' }, inner)
      : el('div', { class: 'unlinked' }, inner));
  }));
}

/* ---------- Inline forms --------------------------------------------- */

function field(labelText, control, { help, required } = {}) {
  const id = control.id || `f-${Math.random().toString(36).slice(2, 9)}`;
  control.id = id;
  return el('div', { class: 'field' },
    el('label', { for: id }, labelText, required ? el('span', { class: 'req', 'aria-hidden': 'true', text: ' *' }) : null),
    control,
    help ? el('div', { class: 'field-help', text: help }) : null);
}

function selectOf(name, options, selected) {
  return el('select', { name }, options.map(([value, label]) => el('option', { value, selected: value === selected, text: label })));
}

/**
 * A collapsible "+ Add …" form. `build(form)` returns field nodes; `submit(data)` posts.
 * Closes on success and calls `after(result)`.
 */
function inlineForm(summaryText, build, submit, after, submitLabel = 'Save') {
  const errorP = el('p', { class: 'form-error', role: 'alert', hidden: true });
  const submitBtn = el('button', { type: 'submit', class: 'btn primary', text: submitLabel });
  const details = el('details', { class: 'inline-form' });
  const form = el('form', { novalidate: false });
  append(form, [build(form), el('div', { class: 'form-actions' },
    submitBtn,
    el('button', { type: 'button', class: 'btn ghost', text: 'Cancel', onclick: () => { details.open = false; } })),
  errorP]);
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    errorP.hidden = true;
    submitBtn.disabled = true;
    try {
      const result = await submit(new FormData(form), form);
      form.reset();
      details.open = false;
      await after?.(result);
    } catch (err) {
      errorP.textContent = err.message || String(err);
      errorP.hidden = false;
    } finally {
      submitBtn.disabled = false;
    }
  });
  details.addEventListener('toggle', () => {
    if (details.open) form.querySelector('input, textarea, select')?.focus();
  });
  append(details, [el('summary', { text: summaryText }), form]);
  return details;
}

const fd = (data, key) => (data.get(key) ?? '').toString();

/* ========================================================================
   Router
   ======================================================================== */

const routes = {
  today: renderToday,
  library: renderLibrary,
  verse: renderVerse,
  lughat: renderLughat,
  channels: renderChannels,
  stats: renderStats,
  capture: renderCapture,
};

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  const parts = path.split('/').filter(Boolean);
  return { view: parts[0] || 'today', arg: parts[1] ? decodeURIComponent(parts[1]) : null, params: new URLSearchParams(query) };
}

let routeToken = 0;
async function route() {
  const { view, arg, params } = parseHash();
  const render = routes[view] || renderToday;
  const navKey = view === 'verse' ? 'library' : (routes[view] ? view : 'today');
  document.querySelectorAll('[data-nav]').forEach((a) => {
    if (a.dataset.nav === navKey) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  document.querySelector('.export-menu')?.removeAttribute('open');
  const token = ++routeToken;
  const main = $main();
  main.replaceChildren(loading());
  const isCurrent = () => token === routeToken;
  try {
    await render(main, { arg, params, isCurrent });
  } catch (err) {
    if (isCurrent()) main.replaceChildren(errorState(err, route));
  }
  if (isCurrent() && !params.has('keep-scroll')) window.scrollTo({ top: 0 });
}

function go(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

/* ========================================================================
   View · Today
   ======================================================================== */

async function renderToday(main, { isCurrent }, preloaded = null) {
  const data = preloaded || await api('/today');
  if (!isCurrent()) return;
  const verse = data?.verse;
  const wrap = el('div', { class: 'today-wrap' });

  const dateText = fmtDate(data?.date || new Date().toISOString(), { weekday: 'long', day: 'numeric', month: 'long' });
  wrap.append(el('p', { class: 'date-line', text: dateText }));

  if (!verse) {
    wrap.append(el('div', { class: 'page' },
      el('p', { class: 'quiet-state', text: 'Your Bayāz is still empty — the first page is waiting.' }),
      el('p', { style: 'text-align:center' }, el('a', { class: 'btn primary', href: '#/capture', text: 'Capture your first verse' }))));
    main.replaceChildren(wrap);
    return;
  }

  const page = el('article', { class: 'page', 'aria-label': 'Today’s verse' });

  // Metadata line
  const poet = poetOf(verse);
  const status = attributionOf(verse);
  const work = verse.work;
  const meta = el('div', { class: 'meta-line' },
    poet ? el('span', { class: 'poet', text: poet }) : el('span', { class: 'poet', text: 'Poet unknown' }),
    status === 'disputed' || status === 'suggested' ? statusBadge(status) : null,
    work?.title ? [el('span', { class: 'sep', text: '·' }), el('span', { text: work.title })] : null,
    verse.role ? [el('span', { class: 'sep', text: '·' }), el('span', { text: roleLabel(verse.role) })] : null,
    el('span', { class: 'sep', text: '·' }),
    el('span', { class: 'reason', text: reasonText(data.reason, verse) }));
  page.append(meta, readingViewer(verse));

  // Understand
  page.append(understandSection(verse));

  // Listen
  if (Array.isArray(verse.recordings) && verse.recordings.length) {
    page.append(el('section', { class: 'section', 'aria-label': 'Listen' },
      el('h2', { class: 'section-title', text: 'Listen' }),
      listenList(verse.recordings)));
  }

  // Absorb
  page.append(absorbSection(verse, async () => {
    const next = await api('/today/next', { method: 'POST' });
    if (isCurrent()) await renderToday(main, { isCurrent }, next);
  }));

  page.append(el('div', { class: 'page-foot' },
    el('span', { class: 'muted mono', text: verse.last_visited_at ? `last read ${fmtDate(verse.last_visited_at)}` : 'first reading' }),
    el('a', { href: `#/verse/${encodeURIComponent(verse.id)}`, text: 'Open full verse page →' })));

  wrap.append(page);
  main.replaceChildren(wrap);
}

function interpretationsByKind(verse) {
  const groups = { literal: [], haqiqi: [], majazi: [], personal: [], other: [] };
  for (const it of verse?.interpretations || []) groups[normKind(it.kind)].push(it);
  return groups;
}

function literalMeaning(groups) {
  return el('div', { class: 'literal-meaning', lang: 'en' },
    el('p', { class: 'meaning-label', text: 'English meaning' }),
    groups.literal.length ? groups.literal.map((it) => [
      el('p', { class: 'prose', text: it.body }),
      it.author ? el('p', { class: 'byline', text: `— ${it.author}` }) : null,
    ]) : el('p', { class: 'empty-line', text: 'No translation saved yet.' }));
}

function understandSection(verse) {
  const groups = interpretationsByKind(verse);
  const tabs = [
    { key: 'words', label: 'Word meanings' },
    { key: 'haqiqi', label: 'Spiritual love' },
    { key: 'majazi', label: 'Romantic love' },
  ];
  const available = tabs.filter((t) => (t.key === 'words' ? (verse.lexemes || []).length : groups[t.key].length));
  const section = el('section', { class: 'section', 'aria-label': 'Understand' }, literalMeaning(groups));
  if (!groups.literal.length) {
    section.append(el('a', { href: `#/verse/${encodeURIComponent(verse.id)}`, text: 'Add a translation on the verse page.' }));
  }
  if (!available.length) return section;

  const panel = el('div', { class: 'tab-panel', role: 'tabpanel' });
  const tablist = el('div', { class: 'tabs', role: 'tablist' });
  const select = (key) => {
    tablist.querySelectorAll('button').forEach((b) => {
      const on = b.dataset.key === key;
      b.setAttribute('aria-selected', String(on));
      b.tabIndex = on ? 0 : -1;
    });
    panel.replaceChildren(key === 'words'
      ? lughatPills(verse.lexemes)
      : el('div', {}, groups[key].map((it) => el('div', { class: 'meaning-block' },
        el('p', { class: 'prose', text: it.body }),
        it.author ? el('p', { class: 'byline', text: `— ${it.author}` }) : null))));
  };
  available.forEach((t) => tablist.append(el('button', {
    type: 'button', role: 'tab', dataset: { key: t.key }, 'aria-selected': 'false', text: t.label,
    onclick: () => select(t.key),
  })));
  tablist.addEventListener('keydown', (ev) => {
    if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
    const btns = [...tablist.querySelectorAll('button')];
    const i = btns.indexOf(document.activeElement);
    if (i < 0) return;
    const next = btns[(i + (ev.key === 'ArrowRight' ? 1 : btns.length - 1)) % btns.length];
    next.focus(); next.click();
  });
  select(available[0].key);
  section.append(tablist, panel);
  return section;
}

function dilButton(verse) {
  let count = Number(verse.dil_count) || 0;
  const label = el('span', { text: count ? `Love · ${count}` : 'Love' });
  const btn = el('button', {
    type: 'button', class: 'btn dil', 'aria-pressed': String(count > 0),
    title: 'This one touched the heart',
    onclick: async () => {
      btn.disabled = true;
      try {
        const res = await api(`/verses/${encodeURIComponent(verse.id)}/dil`, { method: 'POST' });
        count = Number(res?.dil_count ?? count + 1);
        label.textContent = `Love · ${count}`;
        btn.setAttribute('aria-pressed', 'true');
        toast('Kept close to the heart.');
      } catch (err) { toast(err.message, { error: true }); }
      finally { btn.disabled = false; }
    },
  }, el('span', { class: 'heart', 'aria-hidden': 'true', text: '♥' }), label);
  return btn;
}

function absorbSection(verse, onNext) {
  const personal = interpretationsByKind(verse).personal
    .slice().sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));

  const nextBtn = el('button', {
    type: 'button', class: 'btn ghost', text: 'Another page',
    onclick: async () => {
      nextBtn.disabled = true;
      try { await onNext(); } catch (err) { toast(err.message, { error: true }); nextBtn.disabled = false; }
    },
  });

  const textarea = el('textarea', { name: 'body', placeholder: 'What did you hear in it this time?', 'aria-label': 'Your reflection', rows: '3' });
  const status = el('p', { class: 'form-ok', role: 'status', hidden: true });
  const saveBtn = el('button', { type: 'submit', class: 'btn', text: 'Keep this note' });
  const notesHolder = el('div');

  const renderEarlier = () => {
    notesHolder.replaceChildren();
    if (!personal.length) return;
    notesHolder.append(el('details', { class: 'earlier-notes' },
      el('summary', { text: `Read ${personal.length} earlier note${personal.length === 1 ? '' : 's'}` }),
      el('ul', { class: 'note-list' }, personal.map((n) => el('li', {},
        n.created_at ? el('span', { class: 'note-date', text: fmtDate(n.created_at) }) : null,
        el('p', { class: 'prose', text: n.body }))))));
  };

  const form = el('form', { class: 'reflection' }, textarea,
    el('div', { class: 'form-actions' }, saveBtn), status);
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const body = textarea.value.trim();
    if (!body) { textarea.focus(); return; }
    saveBtn.disabled = true; status.hidden = true;
    try {
      const saved = await api(`/verses/${encodeURIComponent(verse.id)}/interpretations`, { method: 'POST', body: { kind: 'personal', body } });
      personal.unshift({ body, created_at: new Date().toISOString(), ...(saved && typeof saved === 'object' && !Array.isArray(saved) && saved.body ? saved : {}) });
      textarea.value = '';
      status.textContent = 'Kept in your Bayāz.';
      status.hidden = false;
      renderEarlier();
    } catch (err) {
      status.textContent = err.message; status.className = 'form-error'; status.hidden = false;
    } finally { saveBtn.disabled = false; }
  });
  textarea.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) form.requestSubmit();
  });

  renderEarlier();
  return el('section', { class: 'section', 'aria-label': 'Absorb' },
    el('h2', { class: 'section-title', text: 'Absorb' }),
    el('div', { class: 'absorb-actions' }, dilButton(verse), nextBtn),
    form, notesHolder);
}

/* ========================================================================
   View · Library & search
   ======================================================================== */

async function renderLibrary(main, { params, isCurrent }) {
  const state = {
    q: params.get('q') || '',
    motif: params.get('motif') || '',
    poet: params.get('poet') || '',
  };

  const input = el('input', {
    type: 'search', id: 'library-search', value: state.q, autocomplete: 'off', spellcheck: 'false',
    placeholder: 'Search Devanagari, Roman or Urdu — e.g. दीवाने, der haram',
    'aria-label': 'Search your Bayāz',
  });
  const motifRow = el('div', { class: 'filter-row', role: 'group', 'aria-label': 'Motifs' }, el('span', { class: 'label', text: 'Motifs' }));
  const poetSelect = el('select', { 'aria-label': 'Poet' }, el('option', { value: '', text: 'All poets' }));
  const results = el('div', {}, loading('Gathering pages…'));

  main.replaceChildren(
    el('header', { class: 'view-head' },
      el('h1', { class: 'view-title', text: 'Library' }),
      el('p', { class: 'view-sub', text: 'Search your verses by sound or script, or browse by theme.' })),
    el('div', { class: 'search-wrap' }, input, el('span', { class: 'kbd', 'aria-hidden': 'true', text: '/' })),
    el('div', { class: 'filters' }, motifRow, el('div', { class: 'filter-row' }, el('span', { class: 'label', text: 'Poet' }), poetSelect)),
    results);

  const syncHash = () => {
    const p = new URLSearchParams();
    if (state.q) p.set('q', state.q);
    if (state.motif) p.set('motif', state.motif);
    if (state.poet) p.set('poet', state.poet);
    const qs = p.toString();
    history.replaceState(null, '', `#/library${qs ? `?${qs}` : ''}`);
  };

  let reqToken = 0;
  const refresh = async () => {
    const mine = ++reqToken;
    syncHash();
    results.replaceChildren(loading(state.q ? 'Listening for matches…' : 'Gathering pages…'));
    try {
      let items, countText;
      if (state.q.trim()) {
        const res = await api(`/search?q=${encodeURIComponent(state.q.trim())}`);
        let hits = res?.items || [];
        if (state.motif) hits = hits.filter((h) => summaryHasMotif(h.verse, state.motif));
        if (state.poet) hits = hits.filter((h) => summaryHasPoet(h.verse, state.poet));
        items = hits.map((h) => ({ verse: h.verse, match_kind: h.match_kind, matched_text: h.matched_text }));
        countText = `${items.length} ${items.length === 1 ? 'match' : 'matches'} for “${state.q.trim()}”`;
      } else {
        const p = new URLSearchParams();
        if (state.motif) p.set('motif', state.motif);
        if (state.poet) p.set('poet', state.poet);
        const res = await api(`/verses${p.toString() ? `?${p}` : ''}`);
        items = (res?.items || []).map((v) => ({ verse: v }));
        const total = res?.total ?? items.length;
        countText = `${total} ${total === 1 ? 'verse' : 'verses'}`;
      }
      if (mine !== reqToken || !isCurrent()) return;
      if (!items.length) {
        results.replaceChildren(el('p', { class: 'quiet-state' },
          state.q ? 'Nothing matched — try another spelling, or the Urdu or Devanagari script.' : 'No verses here yet. ',
          state.q ? null : el('a', { href: '#/capture', text: 'Capture one →' })));
        return;
      }
      results.replaceChildren(
        el('p', { class: 'result-count', text: countText }),
        el('ul', { class: 'verse-list' }, items.map((it) => verseItem(it.verse, it))));
    } catch (err) {
      if (mine === reqToken) results.replaceChildren(errorState(err, refresh));
    }
  };

  input.addEventListener('input', debounce(() => { state.q = input.value; refresh(); }, 220));
  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter') { ev.preventDefault(); state.q = input.value; refresh(); }
  });
  poetSelect.addEventListener('change', () => { state.poet = poetSelect.value; refresh(); });

  // Filters load independently so a slow motif call never blocks reading.
  loadMotifs().then((motifs) => {
    if (!isCurrent()) return;
    if (!motifs.length) { motifRow.append(el('span', { class: 'muted mono', text: 'none yet' })); return; }
    motifs.forEach((m) => {
      const slug = m.slug || m.label;
      const chip = el('button', {
        type: 'button', class: 'chip', 'aria-pressed': String(state.motif === slug),
        onclick: () => {
          state.motif = state.motif === slug ? '' : slug;
          motifRow.querySelectorAll('.chip').forEach((c) => c.setAttribute('aria-pressed', String(c.dataset.slug === state.motif)));
          refresh();
        },
      }, `#${motifLabel(m)}`, m.verse_count ? el('span', { class: 'count', text: m.verse_count }) : null);
      chip.dataset.slug = slug;
      motifRow.append(chip);
    });
  }).catch(() => motifRow.append(el('span', { class: 'muted mono', text: 'unavailable' })));

  loadPoets().then((poets) => {
    if (!isCurrent()) return;
    poets.forEach((p) => poetSelect.append(el('option', {
      value: p.name, selected: state.poet === p.name,
      text: `${p.name}${p.takhallus && p.takhallus !== p.name ? ` (${p.takhallus})` : ''}${p.verse_count ? ` · ${p.verse_count}` : ''}`,
    })));
  }).catch(() => { /* filter simply stays "All poets" */ });

  await refresh();
  if (params.get('focus') === '1') input.focus();
}

function summaryHasMotif(v, slug) {
  const ms = v?.motifs;
  if (!Array.isArray(ms)) return true; // unknown shape: don't hide results
  return ms.some((m) => motifSlug(m) === slug);
}
function summaryHasPoet(v, name) {
  const p = poetOf(v);
  return !p || p === name;
}

function verseItem(v, { match_kind, matched_text, current = false } = {}) {
  if (!v) return null;
  const { roman, urdu, hindi } = summaryLines(v);
  const poet = poetOf(v);
  const workTitle = v.work_title || v.work?.title;
  const status = attributionOf(v);
  return el('li', { class: `verse-item${current ? ' current' : ''}` },
    el('a', { href: `#/verse/${encodeURIComponent(v.id)}`, 'aria-current': current ? 'true' : null },
      scriptLines({ hindi, roman, urdu }),
      v.literal ? el('p', { class: 'summary-meaning', text: v.literal }) : null,
      el('div', { class: 'item-meta' },
        Number.isFinite(v.position) ? el('span', { class: 'pos', text: `#${v.position}` }) : null,
        poet ? el('span', { text: poet }) : null,
        status === 'disputed' || status === 'suggested' ? statusBadge(status) : null,
        workTitle ? el('span', { text: `· ${workTitle}` }) : null,
        v.role ? el('span', { text: `· ${roleLabel(v.role)}` }) : null,
        v.dil_count ? el('span', { class: 'mono', title: 'Hearts given', text: `♥ ${v.dil_count}` }) : null,
        match_kind ? el('span', { class: 'badge match', title: 'Why this verse matched', text: String(match_kind).replace(/_/g, '-') }) : null,
        matched_text && matched_text !== roman && matched_text !== urdu && matched_text !== hindi ? el('span', { class: 'matched', text: `“${matched_text}”` }) : null)));
}

/* ========================================================================
   View · Verse detail
   ======================================================================== */

function authorFinder(verse, post, reload, research) {
  const reading = preferredReading(verse);
  if (research.readingId !== reading?.id) {
    research.readingId = reading?.id;
    research.matches.clear();
    research.started = false;
  }
  const lines = (reading?.lines || []).filter((l) => ['hi', 'ur', 'roman'].includes(l.script));
  const choices = lines.filter((l) => {
    const words = l.text.match(/[\p{L}\p{N}\p{M}]+/gu) || [];
    return words.length >= 3 && words.join(' ').length >= 10 && l.text.length <= 300;
  });
  const choose = selectOf('author-line', choices.map((l, i) => [String(i), `${l.script} · ${l.line_no} · ${l.text}`]), '0');
  const search = el('button', { type: 'button', class: 'btn', text: 'Search archives' });
  const retry = el('button', { type: 'button', class: 'btn ghost', text: 'Check again', hidden: true });
  const status = el('p', { class: 'field-help', role: 'status' });
  const results = el('ul', { class: 'claim-list' });
  const summary = el('summary', { text: 'Find the poet' });
  const finder = el('details', { class: 'author-finder', open: research.open },
    summary, status, retry, results,
    choices.length ? el('div', { class: 'author-search' },
      field('Look up a line from the preferred reading', choose),
      el('div', { class: 'form-actions' }, search,
        el('span', { class: 'field-help', text: 'Sends only this line to Rekhta and Sufinama, plus Hindwi for Hindi.' }))) : null);

  const draw = () => {
    const matches = [...research.matches.values()].sort((a, b) => b.line_numbers.length - a.line_numbers.length || b.exact - a.exact);
    const names = new Set(matches.map((m) => m.person_name));
    const note = names.size > 1 ? 'Several credits found. Check for different sections, spellings or conflicting sources.'
      : matches.length ? 'Check the source before crediting the poet. A matching line can be quoted in another composition.'
      : 'No close matches yet. Try another distinctive line or add a source below.';
    summary.textContent = matches.length ? `Find the poet · ${matches.length} source match${matches.length === 1 ? '' : 'es'}` : 'Find the poet';
    status.textContent = [note, research.notice].filter(Boolean).join(' ');
    results.replaceChildren(...matches.map((m) => {
      const partial = m.line_numbers.length < Math.max(...lines.map((l) => l.line_no));
      const samples = lines.filter((l) => l.script === m.script && m.line_numbers.includes(l.line_no));
      const saved = verse.claims.some((c) => c.person_name === m.person_name && c.evidence.some((e) =>
        e.stance === 'supporting' && e.url === m.url && e.locator === `${m.script} · lines ${m.line_numbers.join(', ')}`));
      const btn = el('button', { class: 'btn', type: 'button', disabled: saved,
        text: saved ? 'Evidence saved' : partial ? 'Save for matched lines' : 'Save as evidence' });
      const error = el('p', { class: 'form-error', role: 'alert', hidden: true });
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          await post('author-evidence', { ...m, reading_id: reading.id });
          cache.poets = null;
          await reload('Evidence saved. Existing attribution decisions are unchanged.');
        } catch (err) {
          btn.disabled = false;
          error.hidden = false;
          error.textContent = err.message;
        }
      });
      return el('li', { class: 'claim' },
        el('div', { class: 'claim-head' }, el('strong', { class: 'who', dir: 'auto', text: m.person_name }),
          el('span', { class: 'stance', text: partial ? 'Selected lines only' : 'Whole reading' })),
        el('p', { class: 'rationale', dir: 'auto', text: samples[0]?.text }),
        el('p', { class: 'source', text: `${m.script} · ${m.exact} exact · ${samples.length - m.exact} close` }),
        samples.length > 1 ? el('details', {},
          el('summary', { text: `See all ${samples.length} matched lines` }),
          samples.map((l) => el('p', { class: 'rationale', dir: 'auto', text: `${l.line_no}. ${l.text}` })))
          : el('span', { class: 'stance', text: `Line ${samples[0]?.line_no}` }),
        el('div', { class: 'form-actions' },
          el('a', { href: safeUrl(m.url), target: '_blank', rel: 'noopener noreferrer', text: m.source_title + ' ↗' }), btn), error);
    }));
  };

  const lookup = async (line) => {
    search.disabled = true;
    retry.hidden = true;
    status.textContent = line ? 'Checking the selected line against poetry archives…' : 'Comparing lines with sourced readings in Bayāz and the Ajab Shahar catalogue…';
    try {
      const response = await post('authors', line ? { reading_id: reading.id, script: line.script, line_no: line.line_no } : {});
      if (research.readingId !== reading.id) return;
      if (response.reading_id !== reading.id) throw new Error('This reading changed. Reopen the verse to search again.');
      for (const m of response.matches) {
        research.matches.set(JSON.stringify([m.person_name, m.url, m.script]), m);
      }
      research.notice = response.unavailable.length ? `Unavailable now — ${response.unavailable.join(', ')}.`
        : line && !response.matches.length ? 'No new match for this line.' : '';
      retry.hidden = !response.unavailable.length || Boolean(line);
      draw();
    } catch (err) {
      status.textContent = err.message;
      retry.hidden = false;
    } finally {
      search.disabled = false;
    }
  };
  retry.onclick = () => lookup();
  search.onclick = () => lookup(choices[choose.selectedIndex]);
  const start = () => {
    research.open = finder.open;
    if (!finder.open || research.started) return;
    research.started = true;
    lookup();
  };
  finder.addEventListener('toggle', start);
  if (research.started) draw();
  else if (finder.open) start();
  return finder;
}

async function renderVerse(main, { arg, params, isCurrent }) {
  const research = { matches: new Map(), open: params.has('authors') };
  if (!arg) { go('#/library'); return; }
  const id = encodeURIComponent(arg);
  const verse = await api(`/verses/${id}`);
  if (!isCurrent()) return;
  api(`/verses/${id}/visit`, { method: 'POST' }).catch(() => { /* a missed visit is harmless */ });

  const reload = async (message) => {
    const fresh = await api(`/verses/${id}`);
    if (!isCurrent()) return;
    const y = window.scrollY;
    main.replaceChildren(verseDetail(fresh, reload, research));
    window.scrollTo({ top: y });
    if (message) toast(message);
  };
  main.replaceChildren(verseDetail(verse, reload, research));
}

function verseDetail(verse, reload, research) {
  const vid = encodeURIComponent(verse.id);
  const post = (path, body) => api(`/verses/${vid}/${path}`, { method: 'POST', body });
  const poet = poetOf(verse);
  const status = attributionOf(verse);
  const work = verse.work;
  const groups = interpretationsByKind(verse);

  const page = el('article', { class: 'page' });

  // Header
  page.append(el('div', { class: 'meta-line' },
    el('span', { class: 'poet', text: poet || 'Poet unknown' }),
    statusBadge(status),
    work?.title ? [el('span', { class: 'sep', text: '·' }), el('span', { text: work.title })] : null,
    verse.role ? [el('span', { class: 'sep', text: '·' }), el('span', { text: roleLabel(verse.role) })] : null,
    Number.isFinite(verse.position) ? el('span', { class: 'mono', text: `Verse ${verse.position}` }) : null));

  page.append(authorFinder(verse, post, reload, research), readingViewer(verse), literalMeaning(groups));

  if (Array.isArray(verse.motifs) && verse.motifs.length) {
    page.append(el('div', { class: 'motif-tags' }, verse.motifs.map((m) =>
      el('a', { href: `#/library?motif=${encodeURIComponent(motifSlug(m))}`, text: `#${motifLabel(m)}` }))));
  }

  page.append(el('div', { class: 'absorb-actions', style: 'justify-content:center;margin:18px 0 0' }, dilButton(verse),
    verse.last_visited_at ? el('span', { class: 'muted mono', text: `last read ${fmtDate(verse.last_visited_at)}` }) : null));

  // Readings
  page.append(el('section', { class: 'section', 'aria-label': 'Readings' },
    el('h2', { class: 'section-title' }, 'Readings',
      el('span', { class: 'hint', text: (verse.readings || []).length > 1 ? 'switch above to compare' : '' })),
    el('ul', { class: 'reading-list' }, (verse.readings || []).map((r) => el('li', { class: 'claim' },
      el('div', { class: 'claim-head' },
        el('span', { class: 'who', text: readingLabel(r, verse.readings) }),
        (r.id === verse.preferred_reading_id || r.is_preferred) ? el('span', { class: 'badge accepted', text: 'preferred' }) : null,
        r.source_label ? el('span', { class: 'stance', text: r.source_label }) : null)))),
    inlineForm('+ Add variant reading', () => [
      el('div', { class: 'field-row' },
        field('Kind', selectOf('kind', [['performed', 'As sung (performed)'], ['published', 'As published'], ['remembered', 'As remembered']], 'performed')),
        field('Source label', el('input', { type: 'text', name: 'source_label', placeholder: 'e.g. Abida Parveen, 1994 live' }))),
      field('Devanagari', el('textarea', { name: 'hindi_lines', class: 'hindi-input', lang: 'hi', rows: '2' }),
        { help: 'Enter the verse in at least one script. Keep the original line breaks.' }),
      field('Roman', el('textarea', { name: 'roman_lines', rows: '2' })),
      field('Urdu script', el('textarea', { name: 'urdu_lines', class: 'urdu-input', dir: 'rtl', lang: 'ur', rows: '2' })),
      el('label', { class: 'check' }, el('input', { type: 'checkbox', name: 'make_preferred' }), 'Make this the preferred reading'),
    ], (data) => {
      const lines = {
        roman_lines: asLines(fd(data, 'roman_lines')),
        urdu_lines: asLines(fd(data, 'urdu_lines')),
        hindi_lines: asLines(fd(data, 'hindi_lines')),
      };
      if (!lines.roman_lines.length && !lines.urdu_lines.length && !lines.hindi_lines.length) {
        throw new Error('Write the reading in Devanagari, Roman or Urdu script first.');
      }
      return post('readings', compact({
        kind: fd(data, 'kind'), source_label: fd(data, 'source_label'),
        ...lines,
        make_preferred: data.get('make_preferred') === 'on',
      }));
    }, () => reload('Reading added.'))));

  // Meanings
  const meaningBlocks = [
    ['haqiqi', 'Spiritual love'],
    ['majazi', 'Romantic love'],
    ['other', 'Other readings'],
  ].filter(([k]) => groups[k].length).map(([k, label]) => el('div', { class: 'meaning-block' },
    el('p', { class: 'meaning-label', text: label }),
    groups[k].map((it) => [el('p', { class: 'prose', text: it.body }), it.author ? el('p', { class: 'byline', text: `— ${it.author}` }) : null])));

  const personal = groups.personal.slice().sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
  page.append(el('section', { class: 'section', 'aria-label': 'Meanings' },
    el('h2', { class: 'section-title', text: 'Understand' }),
    meaningBlocks,
    personal.length ? el('div', { class: 'meaning-block' },
      el('p', { class: 'meaning-label', text: 'Your reflections' }),
      el('ul', { class: 'note-list' }, personal.map((n) => el('li', {},
        n.created_at ? el('span', { class: 'note-date', text: fmtDate(n.created_at) }) : null,
        el('p', { class: 'prose', text: n.body }))))) : null,
    inlineForm('+ Add note / interpretation', () => [
      el('div', { class: 'field-row' },
        field('Kind', selectOf('kind', [['personal', 'Personal reflection'], ['literal', 'English meaning'], ['haqiqi', 'Spiritual love'], ['majazi', 'Romantic love']], 'personal')),
        field('Author', el('input', { type: 'text', name: 'author', placeholder: 'optional — e.g. Faiz’s commentary' }))),
      field('Text', el('textarea', { name: 'body', required: true, rows: '4' }), { required: true }),
    ], (data) => post('interpretations', compact({ kind: fd(data, 'kind'), body: fd(data, 'body'), author: fd(data, 'author') })),
    () => reload('Note kept.'))));

  // Lughat
  page.append(el('section', { class: 'section', 'aria-label': 'Words in this verse' },
    el('h2', { class: 'section-title' }, 'Words in this verse', el('span', { class: 'hint', text: 'tap a word' })),
    lughatPills(verse.lexemes)));

  // Attribution & evidence
  const claims = (verse.claims || []).slice().sort((a, b) => (STATUS_RANK[a.status] ?? 9) - (STATUS_RANK[b.status] ?? 9));
  page.append(el('section', { class: 'section', 'aria-label': 'Attribution and evidence' },
    el('h2', { class: 'section-title', text: 'Attribution & evidence' }),
    claims.length ? el('ul', { class: 'claim-list' }, claims.map((c) => {
      return el('li', { class: 'claim' },
        el('div', { class: 'claim-head' },
          el('span', { class: 'who', text: c.person_name || c.person?.name || 'Unknown' }),
          statusBadge(c.status),
          c.relation === 'excerpt' ? el('span', { class: 'stance', text: 'Selected lines only' }) : null),
        c.rationale ? el('p', { class: 'rationale', text: c.rationale }) : null,
        (c.evidence || []).map((e) => {
          const url = safeUrl(e.url);
          return el('p', { class: 'source' }, titleCase(e.stance), ' · ',
            url ? el('a', { href: url, target: '_blank', rel: 'noopener noreferrer', text: e.source_title || url }) : e.source_title,
            e.locator ? ` · ${e.locator}` : null);
        }));
    })) : el('p', { class: 'empty-line', text: 'No attribution recorded yet.' }),
    inlineForm('+ Add attribution claim', () => [
      el('div', { class: 'field-row' },
        field('Poet / person', el('input', { type: 'text', name: 'person_name', required: true, list: 'poet-names' }), { required: true }),
        field('Status', selectOf('status', [['accepted', 'accepted'], ['supported', 'supported'], ['suggested', 'suggested'], ['disputed', 'disputed']], 'suggested'))),
      field('Rationale', el('textarea', { name: 'rationale', rows: '2', placeholder: 'Evidence such as a pen name in the closing couplet or a published source' })),
      el('div', { class: 'field-row' },
        field('Source title', el('input', { type: 'text', name: 'source_title', placeholder: 'e.g. Kulliyat, Rekhta' })),
        field('Source URL', el('input', { type: 'url', name: 'source_url', placeholder: 'https://…' }))),
      field('Stance', selectOf('stance', [['supporting', 'Supporting'], ['contradicting', 'Contradicting']], 'supporting')),
      poetDatalist(),
    ], (data) => post('claims', compact({
      person_name: fd(data, 'person_name'), status: fd(data, 'status'), rationale: fd(data, 'rationale'),
      source_title: fd(data, 'source_title'), source_url: fd(data, 'source_url'), stance: fd(data, 'stance'),
    })), () => reload('Claim recorded.'))));

  // Recordings
  page.append(el('section', { class: 'section', 'aria-label': 'Recordings and timestamps' },
    el('h2', { class: 'section-title', text: 'Recordings & timestamps' }),
    (verse.recordings || []).length ? listenList(verse.recordings) : el('p', { class: 'empty-line', text: 'No recordings saved yet.' }),
    inlineForm('+ Add recording / timestamp', () => [
      el('div', { class: 'field-row' },
        field('Performer', el('input', { type: 'text', name: 'performer', required: true, placeholder: 'e.g. Nusrat Fateh Ali Khan' }), { required: true }),
        field('Title', el('input', { type: 'text', name: 'title', placeholder: 'optional' }))),
      field('URL', el('input', { type: 'url', name: 'url', required: true, placeholder: 'https://youtube.com/watch?v=…' }), { required: true }),
      el('div', { class: 'field-row' },
        field('Timestamp', el('input', { type: 'text', name: 'timestamp', placeholder: '14:20 or 14m20s', inputmode: 'text' })),
        field('Role', selectOf('role', [['base', 'base'], ['girah', 'Inserted verse'], ['stage_addition', 'stage addition']], 'base'))),
      field('Note', el('input', { type: 'text', name: 'note', placeholder: 'optional — e.g. repeated thrice, sargam before' })),
    ], (data) => {
      const ts = fd(data, 'timestamp');
      if (ts && parseTimestamp(ts) === null) throw new Error('Timestamp should look like 14:20, 1:02:03 or 14m20s.');
      return post('recordings', compact({
        performer: fd(data, 'performer'), title: fd(data, 'title'), url: fd(data, 'url'),
        timestamp: ts, role: fd(data, 'role'), note: fd(data, 'note'),
      }));
    }, () => reload('Recording saved.'))));

  // Siblings
  const siblings = Array.isArray(verse.work_siblings) ? verse.work_siblings : [];
  if (siblings.length) {
    const all = siblings.some((s) => String(s.id) === String(verse.id))
      ? siblings
      : [...siblings, (() => {
        const first = summaryLines(verse);
        return { ...verse, position: verse.position, roman_first_line: first.roman, urdu_first_line: first.urdu, hindi_first_line: first.hindi };
      })()];
    all.sort((a, b) => (a.position ?? 1e9) - (b.position ?? 1e9));
    page.append(el('section', { class: 'section', 'aria-label': 'The whole ghazal' },
      el('h2', { class: 'section-title' }, `From the same ${work?.kind ? String(work.kind).toLowerCase() : 'work'}`,
        work?.title ? el('span', { class: 'hint', text: work.title }) : null,
        work?.radif ? el('span', { class: 'hint', text: `Refrain · ${work.radif}` }) : null),
      el('ul', { class: 'verse-list' }, all.map((s) => verseItem(s, { current: String(s.id) === String(verse.id) })))));
  }

  return el('div', {},
    el('a', { class: 'back-link', href: '#/library', text: '← Library' }),
    page);
}

function poetDatalist() {
  const list = el('datalist', { id: 'poet-names' });
  loadPoets().then((poets) => poets.forEach((p) => list.append(el('option', { value: p.name })))).catch(() => {});
  return list;
}

/* ========================================================================
   View · Lughat
   ======================================================================== */

async function renderLughat(main, { params, isCurrent }) {
  const res = await api('/lughat');
  if (!isCurrent()) return;
  const items = res?.items || [];
  const input = el('input', {
    type: 'search', value: params.get('q') || '', autocomplete: 'off',
    placeholder: 'Search by word or meaning — e.g. फ़ना, fana, mirror', 'aria-label': 'Filter the glossary',
  });
  const origins = [...new Set(items.map((i) => i.origin).filter(Boolean))].sort();
  let origin = '';
  const originRow = origins.length > 1 ? el('div', { class: 'filter-row', role: 'group', 'aria-label': 'Origin' },
    el('span', { class: 'label', text: 'Origin' }),
    origins.map((o) => el('button', {
      type: 'button', class: 'chip', 'aria-pressed': 'false', dataset: { origin: o }, text: o,
      onclick: (ev) => {
        origin = origin === o ? '' : o;
        ev.currentTarget.parentElement.querySelectorAll('.chip').forEach((c) => c.setAttribute('aria-pressed', String(c.dataset.origin === origin)));
        draw();
      },
    }))) : null;
  const list = el('div');

  const fold = (s) => normWord(String(s || '')).replace(/(.)\1+/g, '$1');
  const draw = () => {
    const q = input.value.trim();
    const fq = fold(q.replace(/\s+/g, ''));
    const shown = items.filter((lx) => {
      if (origin && lx.origin !== origin) return false;
      if (!q) return true;
      const hay = [lx.headword_roman, lx.headword_ur, lx.headword_hi, lx.gloss, lx.resonance].map((x) => fold(String(x || '').replace(/\s+/g, '')));
      return hay.some((h) => h.includes(fq));
    });
    if (!items.length) {
      list.replaceChildren(el('p', { class: 'quiet-state', text: 'Your glossary is empty. Words gather here as you annotate verses.' }));
      return;
    }
    if (!shown.length) { list.replaceChildren(el('p', { class: 'quiet-state', text: 'No word matches that.' })); return; }
    list.replaceChildren(
      el('p', { class: 'result-count', text: `${shown.length} ${shown.length === 1 ? 'word' : 'words'}` }),
      el('ul', { class: 'lughat-list' }, shown.map(lughatEntry)));
  };
  input.addEventListener('input', debounce(draw, 120));

  main.replaceChildren(
    el('header', { class: 'view-head' },
      el('h1', { class: 'view-title', text: 'Glossary' }),
      el('p', { class: 'view-sub', text: 'Look up a word, its English meaning and the verses where it appears.' })),
    el('div', { class: 'search-wrap' }, input),
    originRow ? el('div', { class: 'filters' }, originRow) : null,
    list);
  draw();
}

function lughatEntry(lx) {
  const verses = Array.isArray(lx.verses) ? lx.verses : [];
  return el('li', { class: 'lughat-entry' },
    el('div', { class: 'lughat-head' },
      headword(lx),
      lx.origin ? el('span', { class: 'badge', text: lx.origin }) : null),
    lx.gloss ? el('p', { class: 'gloss-line', text: lx.gloss }) : null,
    lx.resonance ? el('p', { class: 'resonance', text: lx.resonance }) : null,
    verses.length ? el('details', {},
      el('summary', { text: `Appears in ${verses.length} ${verses.length === 1 ? 'verse' : 'verses'}` }),
      el('ul', { class: 'occurrences' }, verses.map((v) => {
        const first = summaryLines(v);
        return el('li', {},
          el('a', { href: `#/verse/${encodeURIComponent(v.id)}` },
            scriptLines(first),
            v.poet_name ? el('span', { class: 'by', text: v.poet_name }) : null));
      }))) : null);
}

/* ========================================================================
   View · Channels (saved YouTube channels)
   ======================================================================== */

const youtubeWatchUrl = (v) => safeUrl(v?.url) || (v?.video_id ? `https://www.youtube.com/watch?v=${encodeURIComponent(v.video_id)}` : null);

function captureFromYoutube(url) {
  go(`#/capture?yt=${encodeURIComponent(url)}`);
}

async function renderChannels(main, { arg, isCurrent }) {
  const res = await api('/channels');
  if (!isCurrent()) return;
  const list = el('div');

  const draw = (items) => {
    if (!items.length) {
      list.replaceChildren(el('p', { class: 'quiet-state', text: 'No channels saved yet — add one below to browse its recordings.' }));
      return;
    }
    list.replaceChildren(el('ul', { class: 'channel-list' }, items.map((ch) => channelCard(ch, { open: arg !== null && String(ch.id) === String(arg) }))));
  };

  const addForm = inlineForm('+ Add YouTube channel', () => [
    el('div', { class: 'field-row' },
      field('Name', el('input', { type: 'text', name: 'name', required: true, placeholder: 'e.g. ajab shahar - kabir project' }), { required: true }),
      field('Tradition', el('input', { type: 'text', name: 'tradition', placeholder: 'e.g. Kabir · Bhakti & Sufi folk' }))),
    field('YouTube URL', el('input', { type: 'url', name: 'url', required: true, placeholder: 'https://www.youtube.com/@…' }), { required: true }),
    field('Notes', el('textarea', { name: 'notes', rows: '2', placeholder: 'optional — what you go there to hear' })),
  ], (data) => {
    if (!safeUrl(fd(data, 'url'))) throw new Error('The channel URL should start with https://');
    return api('/channels', { method: 'POST', body: compact({
      name: fd(data, 'name'), url: fd(data, 'url'), tradition: fd(data, 'tradition'), notes: fd(data, 'notes'),
    }) });
  }, async () => {
    const fresh = await api('/channels');
    if (!isCurrent()) return;
    draw(fresh?.items || []);
    toast('Channel saved.');
  }, 'Save channel');

  main.replaceChildren(
    el('header', { class: 'view-head' },
      el('h1', { class: 'view-title', text: 'Channels' }),
      el('p', { class: 'view-sub', text: 'Saved YouTube channels — wander their recordings and collect a verse with its subtitles.' })),
    list,
    addForm);
  draw(res?.items || []);
}

const hasNum = (x) => x !== null && x !== undefined && x !== '' && Number.isFinite(Number(x));

/** "278 on channel · 2 stored · 5 transcribed" — only the parts the server sent. */
function channelLedger(ch) {
  const parts = [];
  if (hasNum(ch.total_videos)) parts.push(`${fmtCount(ch.total_videos)} on channel`);
  if (hasNum(ch.stored_videos)) parts.push(`${fmtCount(ch.stored_videos)} stored`);
  if (hasNum(ch.transcribed_videos)) parts.push(`${fmtCount(ch.transcribed_videos)} transcribed`);
  if (!parts.length && hasNum(ch.cached_video_count) && Number(ch.cached_video_count) > 0) parts.push(`${fmtCount(ch.cached_video_count)} cached`);
  return parts.join(' · ');
}

const normTitle = (s) => String(s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();

function channelCard(ch, { open = false } = {}) {
  const href = safeUrl(ch.url);
  const panel = el('div', { class: 'channel-videos', hidden: true });
  const ledger = el('span', { class: 'mono channel-ledger', text: channelLedger(ch) });
  const syncNote = el('p', { class: 'sync-status', role: 'status', 'aria-live': 'polite' });
  let loaded = false;

  const browseBtn = el('button', {
    type: 'button', class: 'btn', 'aria-expanded': 'false', text: 'Browse videos',
    onclick: () => {
      const opening = panel.hidden;
      panel.hidden = !opening;
      browseBtn.setAttribute('aria-expanded', String(opening));
      browseBtn.textContent = opening ? 'Hide videos' : 'Browse videos';
      if (opening && !loaded) loadVideos(false);
    },
  });

  const syncBtn = el('button', {
    type: 'button', class: 'btn ghost', text: 'Sync full catalog',
    title: 'Count and index every video on this channel via yt-dlp',
    onclick: async () => {
      syncBtn.disabled = true;
      syncBtn.textContent = 'Syncing…';
      syncNote.classList.remove('form-error');
      syncNote.textContent = 'Syncing the full catalog via yt-dlp…';
      try {
        const stats = await api(`/channels/${encodeURIComponent(ch.id)}/sync`, { method: 'POST' });
        if (stats && typeof stats === 'object') Object.assign(ch, stats);
        ledger.textContent = channelLedger(ch);
        syncNote.textContent = hasNum(ch.total_videos) ? `Catalog synced — ${fmtCount(ch.total_videos)} videos on the channel.` : 'Catalog synced.';
        if (loaded) loadVideos(false);
      } catch (err) {
        syncNote.classList.add('form-error');
        syncNote.textContent = err.message || String(err);
      } finally {
        syncBtn.disabled = false;
        syncBtn.textContent = 'Sync full catalog';
      }
    },
  });

  let reqToken = 0;
  const loadVideos = async (refresh) => {
    const mine = ++reqToken;
    loaded = true;
    panel.replaceChildren(loading(refresh ? 'Asking YouTube for the latest uploads…' : 'Gathering videos…'));
    try {
      const res = await api(`/channels/${encodeURIComponent(ch.id)}/videos?refresh=${refresh ? 'true' : 'false'}&limit=500`);
      if (mine !== reqToken) return;
      const items = res?.items || [];
      const refreshBtn = el('button', {
        type: 'button', class: 'btn ghost', text: 'Refresh from YouTube',
        title: 'Fetch the newest uploads via yt-dlp',
        onclick: () => loadVideos(true),
      });
      const countLabel = el('span', { class: 'result-count' });
      const listWrap = el('div');
      const rows = items.map((v) => ({ v, key: normTitle(`${v.title || ''} ${v.video_id || ''}`), node: videoRow(v) }));
      const noun = (n) => `${fmtCount(n)} ${n === 1 ? 'video' : 'videos'}`;

      const applyFilter = (q) => {
        const needle = normTitle(q).trim();
        const shown = needle ? rows.filter((r) => r.key.includes(needle)) : rows;
        countLabel.textContent = needle ? `${fmtCount(shown.length)} of ${noun(rows.length)}` : noun(rows.length);
        listWrap.replaceChildren(shown.length
          ? el('ul', { class: 'video-list' }, shown.map((r) => r.node))
          : el('p', { class: 'empty-line', text: `No video titles match “${q.trim()}”.` }));
      };

      const filter = items.length > 1 ? el('input', {
        type: 'search', class: 'video-filter', placeholder: 'Filter videos by title…',
        'aria-label': 'Filter videos by title', autocomplete: 'off', spellcheck: 'false',
        oninput: debounce((e) => applyFilter(e.target.value), 120),
      }) : null;

      panel.replaceChildren(
        el('div', { class: 'videos-head' }, countLabel, refreshBtn),
        filter,
        items.length
          ? listWrap
          : el('p', { class: 'empty-line', text: refresh ? 'YouTube returned no videos for this channel.' : 'No videos cached yet — refresh from YouTube or sync the full catalog.' }));
      if (items.length) applyFilter('');
    } catch (err) {
      if (mine !== reqToken) return;
      panel.replaceChildren(errorState(err, () => loadVideos(refresh)));
    }
  };

  const card = el('li', { class: 'channel-card' },
    el('h2', { class: 'channel-name', text: ch.name || 'Untitled channel' }),
    ch.tradition ? el('p', { class: 'channel-tradition', text: ch.tradition }) : null,
    ch.notes ? el('p', { class: 'channel-notes', text: ch.notes }) : null,
    el('div', { class: 'channel-meta' },
      ledger,
      href ? el('a', { href, target: '_blank', rel: 'noopener noreferrer', text: 'On YouTube ↗' }) : null,
      el('span', { class: 'spacer' }),
      syncBtn,
      browseBtn),
    syncNote,
    panel);
  if (open) queueMicrotask(() => browseBtn.click());
  return card;
}

function videoBadges(v) {
  const stored = Number(v.stored_verse_count) || 0;
  const badges = [];
  if (stored > 0) badges.push(el('span', { class: 'badge vstat stored', title: `${stored} ${stored === 1 ? 'verse' : 'verses'} stored in Bayāz`, text: `Stored · ${stored}` }));
  if (v.transcribed) {
    const langs = Array.isArray(v.subtitle_languages) ? v.subtitle_languages.filter(Boolean).join(', ') : '';
    badges.push(el('span', { class: 'badge vstat transcribed', title: langs ? `Subtitles: ${langs}` : 'Subtitles fetched', text: 'Transcribed' }));
  } else if (v.inspected) {
    badges.push(el('span', { class: 'badge vstat inspected', title: 'Inspected in Capture', text: 'Inspected' }));
  }
  return badges.length ? el('span', { class: 'video-badges' }, badges) : null;
}

function videoRow(v) {
  const href = youtubeWatchUrl(v);
  const label = v.duration_label || (Number.isFinite(v.duration_s) ? fmtSeconds(v.duration_s) : '');
  return el('li', { class: 'video-row' },
    el('span', { class: 'video-title', text: v.title || v.video_id || 'Untitled video' }),
    videoBadges(v),
    label ? el('span', { class: 'duration', text: label }) : null,
    href ? el('a', { class: 'watch', href, target: '_blank', rel: 'noopener noreferrer', text: 'Watch ↗' }) : null,
    href ? el('button', { type: 'button', class: 'btn', text: 'Inspect & collect →', onclick: () => captureFromYoutube(href) }) : null);
}

/* ========================================================================
   View · Stats (archive ledger & channel progress)
   ======================================================================== */

/** "1,284" for numbers; "—" for null/undefined/NaN. */
function fmtCount(n) {
  if (n === null || n === undefined || n === '') return '—';
  const num = Number(n);
  return Number.isFinite(num) ? num.toLocaleString() : '—';
}

/** Ratio in [0, 1] (0 when the denominator is missing or zero). */
function ratio(n, d) {
  const a = Number(n), b = Number(d);
  if (!Number.isFinite(a) || !Number.isFinite(b) || b <= 0) return 0;
  return Math.max(0, Math.min(1, a / b));
}

/** "0.7%" · "12%" · "100%" — one decimal only below 10%. */
function fmtPct(n, d) {
  const r = ratio(n, d) * 100;
  if (r === 0) return '0%';
  return `${r < 10 ? r.toFixed(1) : Math.round(r)}%`;
}

/** 152280 → "42h 18m" · 1800 → "30m". */
function fmtRuntime(total) {
  const s = Number(total);
  if (!Number.isFinite(s) || s <= 0) return '';
  const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
  if (!h) return `${Math.max(1, m)}m`;
  return m ? `${h.toLocaleString()}h ${m}m` : `${h.toLocaleString()}h`;
}

/** Server timestamps without a zone are UTC (SQLite style); read them as such. */
function parseServerTime(iso) {
  if (!iso) return null;
  let s = String(iso).trim();
  if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(s)) s = `${s.replace(' ', 'T')}Z`;
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** "just now" · "3 h ago" · "yesterday" · "5 days ago" · "11 Dec 2026". */
function fmtRelative(iso) {
  const d = parseServerTime(iso);
  if (!d) return iso ? String(iso) : '';
  const mins = Math.max(0, Math.round((Date.now() - d.getTime()) / 60000));
  if (mins < 2) return 'just now';
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days === 1) return 'yesterday';
  if (days < 30) return `${days} days ago`;
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

/** A hairline proportion bar. layers: [{ value: 0..1, tone }] drawn back-to-front. */
function thinBar(layers, label) {
  const track = el('div', { class: 'thin-bar', role: 'img', 'aria-label': label || null });
  for (const { value, tone } of layers) {
    const fill = el('span', { class: `thin-fill ${tone || ''}`.trim() });
    fill.style.width = `${(Math.max(0, Math.min(1, value)) * 100).toFixed(2)}%`;
    track.append(fill);
  }
  return track;
}

/** One labelled ledger bar row: label · count · bar · percentage. */
function ledgerBar(label, count, total, tone = '') {
  return el('li', { class: 'ledger-row' },
    el('span', { class: 'ledger-label', text: label }),
    el('span', { class: 'ledger-count mono', text: `${fmtCount(count)} · ${fmtPct(count, total)}` }),
    thinBar([{ value: ratio(count, total), tone }], `${label}: ${fmtCount(count)} of ${fmtCount(total)}`));
}

function figure(value, label, note) {
  return el('div', { class: 'figure' },
    el('span', { class: 'figure-value', text: value }),
    el('span', { class: 'figure-label', text: label }),
    note ? el('span', { class: 'figure-note', text: note }) : null);
}

function syncErrorText(e) {
  if (!e) return '';
  if (typeof e === 'string') return e;
  const who = e.name || e.channel_name || e.channel || e.channel_id || e.id;
  const why = e.error || e.detail || e.message || '';
  return [who, why].filter(Boolean).join(': ') || JSON.stringify(e);
}

async function renderStats(main, { isCurrent }) {
  let data = await api('/dashboard');
  if (!isCurrent()) return;

  const status = el('p', { class: 'sync-status', role: 'status', 'aria-live': 'polite' });
  const body = el('div', { class: 'stats-body' });
  let busy = false;

  const setBusy = (on, text = '') => {
    busy = on;
    main.querySelectorAll('[data-sync]').forEach((b) => { b.disabled = on; });
    status.textContent = text;
    status.classList.remove('form-error');
  };

  const refresh = async () => {
    const fresh = await api('/dashboard');
    if (!isCurrent()) return;
    data = fresh || {};
    draw();
  };

  const syncAllBtn = el('button', {
    type: 'button', class: 'btn primary', dataset: { sync: 'all' }, text: 'Sync all channels',
    title: 'Count every video on each saved channel via yt-dlp',
    onclick: async () => {
      if (busy) return;
      setBusy(true, 'Syncing channel catalogs via yt-dlp…');
      try {
        const res = await api('/channels/sync-all', { method: 'POST' });
        if (!isCurrent()) return;
        if (res && typeof res === 'object' && res.overview) { data = res; draw(); } else await refresh();
        if (!isCurrent()) return;
        const errors = Array.isArray(res?.sync_errors) ? res.sync_errors : [];
        setBusy(false, errors.length ? '' : `Catalogs synced ${fmtRelative(new Date().toISOString())}.`);
        if (errors.length) {
          status.classList.add('form-error');
          status.textContent = `${errors.length} ${errors.length === 1 ? 'channel' : 'channels'} could not be synced — ${errors.map(syncErrorText).join(' · ')}`;
        } else toast('All channel catalogs synced.');
      } catch (err) {
        if (!isCurrent()) return;
        setBusy(false);
        status.classList.add('form-error');
        status.textContent = err.message || String(err);
      }
    },
  });

  const syncOne = async (ch, btn) => {
    if (busy) return;
    setBusy(true, `Syncing ${ch.name || 'channel'} catalog via yt-dlp…`);
    btn.textContent = 'Syncing…';
    try {
      await api(`/channels/${encodeURIComponent(ch.id)}/sync`, { method: 'POST' });
      if (!isCurrent()) return;
      await refresh();
      if (!isCurrent()) return;
      setBusy(false, '');
      toast(`${ch.name || 'Channel'} catalog synced.`);
    } catch (err) {
      if (!isCurrent()) return;
      setBusy(false);
      btn.textContent = 'Sync full catalog';
      status.classList.add('form-error');
      status.textContent = err.message || String(err);
    }
  };

  const draw = () => {
    const ov = data?.overview || {};
    const channels = Array.isArray(data?.channels) ? data.channels : [];
    body.replaceChildren(
      channelProgressSection(ov, channels, syncOne),
      storehouseSection(ov),
      coverageSection(ov, data?.scripts || {}, data?.coverage || {}, data?.attribution || []),
      lovedSection(data?.top_poets || [], data?.top_motifs || [], data?.most_loved || []));
    main.querySelectorAll('[data-sync]').forEach((b) => { b.disabled = busy; });
  };

  main.replaceChildren(
    el('header', { class: 'view-head stats-head' },
      el('div', { class: 'stats-head-text' },
        el('h1', { class: 'view-title', text: 'Archive & Channels' }),
        el('p', { class: 'view-sub', text: 'A ledger of the notebook — what the channels hold, what has been gathered, and how deeply it is understood.' })),
      syncAllBtn),
    status,
    body);
  draw();
}

function channelProgressSection(ov, channels, syncOne) {
  const strip = el('div', { class: 'figure-strip' },
    figure(fmtCount(ov.total_channel_videos), 'On channels'),
    figure(fmtCount(ov.indexed_channel_videos), 'Indexed locally'),
    figure(fmtCount(ov.inspected_videos), 'Inspected'),
    figure(fmtCount(ov.transcribed_videos), 'Transcribed', 'subtitled'),
    figure(fmtCount(ov.stored_videos), 'Stored in Bayāz'));

  return el('section', { class: 'stats-section', 'aria-labelledby': 'stats-channels' },
    el('h2', { class: 'section-title', id: 'stats-channels' }, 'Channel progress',
      el('span', { class: 'hint', text: channels.length ? `${channels.length} ${channels.length === 1 ? 'channel' : 'channels'}` : '' })),
    strip,
    channels.length
      ? el('ul', { class: 'progress-list' }, channels.map((ch) => channelProgressCard(ch, syncOne)))
      : el('p', { class: 'empty-line' }, 'No channels saved yet — ', el('a', { href: '#/channels', text: 'add one in Channels' }), '.'));
}

function channelProgressCard(ch, syncOne) {
  const href = safeUrl(ch.url);
  const total = ch.total_videos;
  const hasTotal = total !== null && total !== undefined && Number(total) > 0;
  const runtime = fmtRuntime(ch.total_duration_s);
  const synced = ch.last_synced_at && total !== null && total !== undefined
    ? `Synced ${fmtRelative(ch.last_synced_at)}`
    : 'Not synced yet — click Sync catalog to count all videos';

  const syncBtn = el('button', {
    type: 'button', class: 'btn', dataset: { sync: String(ch.id) }, text: 'Sync full catalog',
    onclick: (e) => syncOne(ch, e.currentTarget),
  });

  const stored = Number(ch.stored_videos) || 0;
  const transcribed = Number(ch.transcribed_videos) || 0;
  const inspected = Number(ch.inspected_videos) || 0;

  return el('li', { class: 'progress-card' },
    el('div', { class: 'progress-head' },
      el('div', null,
        el('h3', { class: 'channel-name' },
          href ? el('a', { href, target: '_blank', rel: 'noopener noreferrer', text: ch.name || 'Untitled channel' }) : (ch.name || 'Untitled channel')),
        ch.tradition ? el('p', { class: 'channel-tradition', text: ch.tradition }) : null),
      el('p', { class: 'synced-line', text: synced })),
    el('dl', { class: 'metric-row' },
      metric('On channel', fmtCount(total)),
      metric('Indexed', fmtCount(ch.indexed_videos)),
      metric('Inspected', fmtCount(ch.inspected_videos)),
      metric('Transcribed', fmtCount(ch.transcribed_videos)),
      metric('Stored', `${fmtCount(ch.stored_videos)}`, `${fmtCount(ch.stored_verses)} verses`),
      runtime ? metric('Runtime', runtime) : null),
    hasTotal
      ? el('div', { class: 'progress-block' },
        thinBar([
          { value: ratio(inspected, total), tone: 'faint' },
          { value: ratio(transcribed, total), tone: 'mid' },
          { value: ratio(stored, total), tone: 'strong' },
        ], `${stored} of ${total} stored, ${transcribed} transcribed, ${inspected} inspected`),
        el('p', { class: 'progress-caption' },
          el('span', { class: 'key strong' }), `${fmtCount(stored)} of ${fmtCount(total)} stored · ${fmtPct(stored, total)}`,
          el('span', { class: 'sep', text: ' · ' }),
          el('span', { class: 'key mid' }), `${fmtCount(transcribed)} transcribed · ${fmtPct(transcribed, total)}`,
          el('span', { class: 'sep', text: ' · ' }),
          el('span', { class: 'key faint' }), `${fmtCount(inspected)} inspected`))
      : null,
    el('div', { class: 'channel-meta' },
      syncBtn,
      el('span', { class: 'spacer' }),
      el('a', { href: `#/channels/${encodeURIComponent(ch.id)}`, text: 'Browse videos →' })));
}

function metric(label, value, note) {
  return el('div', { class: 'metric' },
    el('dt', { text: label }),
    el('dd', null, el('span', { class: 'metric-value', text: value }), note ? el('span', { class: 'metric-note', text: note }) : null));
}

function storehouseSection(ov) {
  return el('section', { class: 'stats-section', 'aria-labelledby': 'stats-store' },
    el('h2', { class: 'section-title', id: 'stats-store', text: 'Your storehouse' }),
    el('div', { class: 'figure-grid' },
      figure(fmtCount(ov.verses), 'Verses'),
      figure(fmtCount(ov.works), 'Works'),
      figure(fmtCount(ov.poets), 'Poets'),
      figure(fmtCount(ov.performers), 'Performers'),
      figure(fmtCount(ov.lexemes), 'Glossary words'),
      figure(fmtCount(ov.motifs), 'Motifs'),
      figure(fmtCount(ov.recordings), 'Recordings'),
      figure(fmtCount(ov.reflections), 'Personal notes'),
      figure(fmtCount(ov.total_dil), 'Hearts given'),
      figure(`${fmtCount(ov.visited_verses)} · ${fmtCount(ov.unvisited_verses)}`, 'Visited · Waiting',
        `${fmtCount(ov.visited_verses)} visited · ${fmtCount(ov.unvisited_verses)} waiting`)));
}

const ATTRIBUTION_ORDER = ['accepted', 'traditional', 'suggested', 'disputed', 'unattributed'];
const ATTRIBUTION_TONE = { accepted: 'ok', supported: 'ok', traditional: 'mid', suggested: 'warn', disputed: 'danger', unattributed: 'faint' };

function coverageSection(ov, scripts, coverage, attribution) {
  const total = Number(ov.verses) || 0;
  const rows = (pairs) => el('ul', { class: 'ledger' }, pairs.map(([label, n, tone]) => ledgerBar(label, n ?? 0, total, tone)));

  const counts = new Map();
  for (const a of Array.isArray(attribution) ? attribution : []) {
    if (a?.status) counts.set(String(a.status), Number(a.count) || 0);
  }
  const statuses = [...ATTRIBUTION_ORDER, ...[...counts.keys()].filter((s) => !ATTRIBUTION_ORDER.includes(s))];
  const attrTotal = [...counts.values()].reduce((a, b) => a + b, 0) || total;

  return el('section', { class: 'stats-section', 'aria-labelledby': 'stats-depth' },
    el('h2', { class: 'section-title', id: 'stats-depth' }, 'Essence & depth',
      el('span', { class: 'hint', text: total ? `out of ${fmtCount(total)} verses` : '' })),
    el('div', { class: 'two-col' },
      el('div', { class: 'col-panel' },
        el('h3', { class: 'panel-title', text: 'Scripts' }),
        rows([
          ['Devanagari', scripts.hindi, 'strong'],
          ['Roman', scripts.roman, 'strong'],
          ['Urdu script', scripts.urdu, 'strong'],
        ]),
        el('h3', { class: 'panel-title', text: 'Meaning & absorption' }),
        rows([
          ['Literal translation', coverage.with_literal],
          ['Spiritual love', coverage.with_haqiqi],
          ['Romantic love', coverage.with_majazi],
          ['Linked glossary', coverage.with_lughat],
          ['Personal notes', coverage.with_personal_note],
          ['Audio timestamps', coverage.with_recording],
          ['Variant readings', coverage.with_variants],
        ])),
      el('div', { class: 'col-panel' },
        el('h3', { class: 'panel-title', text: 'Attribution confidence' }),
        el('ul', { class: 'ledger' }, statuses.map((s) => {
          const n = counts.get(s) || 0;
          return el('li', { class: 'ledger-row' },
            el('span', { class: 'ledger-label' }, el('span', { class: `badge ${s}`, text: s })),
            el('span', { class: 'ledger-count mono', text: `${fmtCount(n)} · ${fmtPct(n, attrTotal)}` }),
            thinBar([{ value: ratio(n, attrTotal), tone: ATTRIBUTION_TONE[s] || '' }], `${s}: ${n}`));
        })))));
}

function lovedSection(poets, motifs, loved) {
  const countNote = (n, one, many) => `${fmtCount(n)} ${Number(n) === 1 ? one : many}`;
  const list = (items, render, empty) => (items.length
    ? el('ol', { class: 'rank-list' }, items.map(render))
    : el('p', { class: 'empty-line', text: empty }));

  return el('section', { class: 'stats-section', 'aria-labelledby': 'stats-loved' },
    el('h2', { class: 'section-title', id: 'stats-loved', text: 'Poets, motifs & most loved' }),
    el('div', { class: 'three-col' },
      el('div', { class: 'col-panel' },
        el('h3', { class: 'panel-title', text: 'Poets' }),
        list(poets, (p) => el('li', null,
          el('a', { href: `#/library?poet=${encodeURIComponent(p.name || '')}` },
            el('span', { class: 'rank-name', text: p.name || 'Unknown' }),
            el('span', { class: 'rank-count mono', text: countNote(p.verse_count, 'verse', 'verses') }))),
        'No poets attributed yet.')),
      el('div', { class: 'col-panel' },
        el('h3', { class: 'panel-title', text: 'Motifs' }),
        list(motifs, (m) => el('li', null,
          el('a', { href: `#/library?motif=${encodeURIComponent(m.slug || '')}` },
            el('span', { class: 'rank-name', text: `#${motifLabel(m)}` }),
            el('span', { class: 'rank-count mono', text: countNote(m.verse_count, 'verse', 'verses') }))),
        'No motifs tagged yet.')),
      el('div', { class: 'col-panel' },
        el('h3', { class: 'panel-title', text: 'Most loved' }),
        list(loved, (v) => el('li', null,
          el('a', { class: 'loved-line', href: `#/verse/${encodeURIComponent(v.id)}` },
            el('span', { class: 'rank-name loved-text', dir: 'auto', text: v.first_line || 'Untitled verse' }),
            el('span', { class: 'rank-count mono' },
              v.poet_name ? `${v.poet_name} · ` : '',
              `♥ ${fmtCount(v.dil_count)} · ${countNote(v.visits, 'visit', 'visits')}`))),
        'No hearts given yet — give a verse a heart to see it here.'))));
}

/* ========================================================================
   View · Capture
   ======================================================================== */

// Only link another performance of a selection when the whole sequence recurs.
function performanceStarts(lines, groups) {
  const first = lines[0];
  if (!first.starts_ms || first.starts_ms.length === 1) return [first.start_ms];
  if (lines.length === 1) return first.starts_ms;
  const timeline = groups.flatMap((group) => group.starts_ms.map((time) => ({ time, group })))
    .sort((a, b) => a.time - b.time);
  const starts = [first.start_ms];
  timeline.forEach(({ time, group }, i) => {
    if (group === first && time > first.start_ms && lines.every((line, j) => timeline[i + j]?.group === line)) {
      starts.push(time);
    }
  });
  return starts;
}

function youtubeInspector(form, { initialUrl = '' } = {}) {
  const urlInput = el('input', {
    type: 'url', value: initialUrl, placeholder: 'https://www.youtube.com/watch?v=…',
    'aria-label': 'YouTube video URL', autocomplete: 'off', spellcheck: 'false',
  });
  const fetchBtn = el('button', { type: 'button', class: 'btn', text: 'Fetch details & subtitles' });
  const status = el('p', { class: 'yt-status', role: 'status', hidden: true });
  const result = el('div');
  const strip = el('details', { class: 'yt-strip', open: Boolean(initialUrl) },
    el('summary', { text: initialUrl ? 'Collect from YouTube' : 'Start from a YouTube video (optional)' }),
    el('p', { class: 'yt-hint', text: 'Paste a link to collect a performance or pick a verse from its subtitles.' }),
    el('div', { class: 'yt-row' }, urlInput, fetchBtn),
    status,
    result);

  let current = null;
  const applyDetails = (data, { quiet = false } = {}) => {
    const c = data?.credits || {};
    const videoUrl = safeUrl(data?.url) || youtubeWatchUrl(data);
    const fields = {
      recording_url: videoUrl, recording_performer: c.performer, poet_name: c.poet,
      source_title: data.title, source_url: videoUrl, reading_kind: 'performed',
    };
    for (const [key, value] of Object.entries(fields)) form.elements.namedItem(key).value = value || '';
    if (!quiet) revealForm(form);
  };

  const inspect = async () => {
    if (fetchBtn.disabled) return;
    const raw = urlInput.value.trim();
    if (!safeUrl(raw)) {
      status.className = 'yt-status form-error';
      status.textContent = 'Paste a full YouTube link, starting with https://';
      status.hidden = false;
      urlInput.focus();
      return;
    }
    strip.open = true;
    fetchBtn.disabled = true;
    urlInput.readOnly = true;
    status.className = 'yt-status';
    status.textContent = 'Reading YouTube details & subtitles via yt-dlp…';
    status.hidden = false;
    result.replaceChildren();
    try {
      const data = await api('/youtube/inspect', { method: 'POST', body: { url: raw } });
      current = data;
      const segs = Array.isArray(data?.segments) ? data.segments : [];
      const folded = segs.length - (data.subtitle_groups?.length ?? segs.length);
      status.textContent = segs.length
        ? `${segs.length} subtitle cues${folded ? ` · ${folded} repeats or partial lines folded` : ''}`
        : 'No human subtitles found. Use the video details and enter the verse below.';
      result.replaceChildren(videoSummary(data, () => applyDetails(data)));
      if (segs.length) result.append(subtitlePicker(data, segs));
    } catch (err) {
      status.className = 'yt-status form-error';
      status.textContent = err.message || String(err);
    } finally {
      fetchBtn.disabled = false;
      urlInput.readOnly = false;
    }
  };

  const subtitlePicker = (data, segs) => {
    const credits = data.credits || {};
    const groups = data.subtitle_groups || segs;
    const filter = el('input', { type: 'search', placeholder: 'Find a phrase or timestamp', 'aria-label': 'Filter subtitle lines', autocomplete: 'off' });
    const countEl = el('span', { class: 'sub-count', 'aria-live': 'polite' });
    const raw = el('input', { type: 'checkbox' });
    const list = el('ul', { class: 'sub-list', 'aria-label': 'Subtitle lines' });
    const add = el('button', { type: 'button', class: 'btn primary' });
    const edit = el('button', { type: 'button', class: 'btn', text: 'Edit before saving' });
    const message = el('p', { class: 'yt-hint', role: 'status' });
    const failure = el('p', { class: 'form-error', role: 'alert', hidden: true });
    let rows = [];
    let saving = false;

    // With no boxes ticked, Add acts on the visible results. A selection spans filters.
    const picked = () => {
      const checked = rows.filter((r) => r.box.checked);
      return (checked.length ? checked : rows.filter((r) => !r.li.hidden)).map((r) => r.seg);
    };
    const sync = () => {
      const selected = rows.filter((r) => r.box.checked);
      const lines = picked();
      const original = lines.some((s) => s.hi || s.ur);
      const n = lines.length;
      const hidden = selected.filter((r) => r.li.hidden).length;
      countEl.textContent = selected.length
        ? `${n} selected${hidden ? ` (${hidden} hidden)` : ''}` : `${n} visible`;
      add.disabled = saving || !original;
      edit.disabled = saving || !n;
      add.textContent = saving ? 'Adding…' : `Add ${n} line${n === 1 ? '' : 's'} to Bayāz`;
      message.textContent = !n ? 'No lines match this filter.'
        : !original ? 'Only English translation here. Edit to add the original verse, or select a Hindi or Urdu line.'
        : 'Saves as one entry. Tick lines to keep just a verse, or use the filter to narrow the selection.';
    };
    const applyFilter = () => {
      const q = normTitle(filter.value.trim());
      rows.forEach((r) => { r.li.hidden = Boolean(q) && !r.hay.includes(q); });
      sync();
    };
    const draw = () => {
      const selected = new Set(rows.filter((r) => r.box.checked).flatMap((r) => r.indices));
      rows = (raw.checked ? segs : groups).map((seg, idx) => {
        const indices = seg.indices || [idx];
        const box = el('input', { type: 'checkbox', checked: indices.some((i) => selected.has(i)) });
        const times = indices.map((i) => segs[i].timestamp_label);
        const repeats = seg.starts_ms?.length || 1;
        const li = el('li', {},
          el('label', { class: 'sub-row' }, box,
            el('span', { class: 'ts', title: times.join(' · ') }, seg.timestamp_label,
              repeats > 1 ? el('small', { text: `× ${repeats}` }) : null),
            el('span', { class: 'sub-text' },
              seg.hi ? el('span', { class: 'hindi', lang: 'hi', text: seg.hi }) : null,
              seg.ur ? el('span', { class: `urdu${seg.hi ? ' optional-urdu' : ''}`, lang: 'ur', dir: 'rtl', text: seg.ur }) : null,
              seg.en ? el('span', { class: 'sub-en', lang: 'en', text: seg.en }) : null)));
        const hay = normTitle(indices.flatMap((i) => [segs[i].hi, segs[i].ur, segs[i].en, segs[i].timestamp_label]).join('\n'));
        return { li, box, seg, hay, indices };
      });
      list.replaceChildren(...rows.map((r) => r.li));
      applyFilter();
    };
    list.addEventListener('change', sync);
    raw.addEventListener('change', draw);
    filter.addEventListener('input', applyFilter);
    const selectVisible = el('button', { type: 'button', class: 'btn ghost', text: 'Select visible',
      onclick: () => { rows.forEach((r) => { if (!r.li.hidden) r.box.checked = true; }); sync(); } });
    const clear = el('button', { type: 'button', class: 'btn ghost', text: 'Clear selection',
      onclick: () => { rows.forEach((r) => { r.box.checked = false; }); sync(); } });

    const textFields = (lines) => {
      const text = (key) => lines.map((s) => s[key]).filter(Boolean);
      const english = text('en');
      const by = english.length && credits.translator ? `\n— translation: ${credits.translator}` : '';
      return { hindi_lines: text('hi'), urdu_lines: text('ur'), literal: english.join('\n') + by };
    };
    edit.addEventListener('click', () => {
      const lines = picked();
      applyDetails(data, { quiet: true });
      for (const [key, value] of Object.entries(textFields(lines))) {
        form.elements.namedItem(key).value = Array.isArray(value) ? value.join('\n') : value;
      }
      const ms = lines[0].start_ms % 1000;
      form.elements.namedItem('timestamp').value = lines[0].timestamp_label + (ms ? '.' + String(ms).padStart(3, '0') : '');
      revealForm(form);
    });
    add.addEventListener('click', async () => {
      const lines = picked();
      if (saving || !lines.length) return;
      saving = true;
      fetchBtn.disabled = true;
      urlInput.readOnly = true;
      failure.hidden = true;
      sync();
      try {
        const body = compact({
          url: data.url, title: data.title, performer: credits.performer, poet: credits.poet,
          ...textFields(lines), starts_ms: performanceStarts(lines, groups),
        });
        const saved = await api('/youtube/add', { method: 'POST', body });
        cache.motifs = null;
        cache.poets = null;
        if (!strip.isConnected) return;
        toast(saved.created ? 'Added to your Bayāz.' : 'Already in your Bayāz. Opening the saved verse.');
        go(`#/verse/${encodeURIComponent(saved.id)}?authors=1`);
      } catch (err) {
        failure.textContent = err.message || String(err);
        failure.hidden = false;
      } finally {
        saving = false;
        fetchBtn.disabled = false;
        urlInput.readOnly = false;
        sync();
      }
    });

    draw();
    return el('div', { class: 'sub-picker' },
      el('div', { class: 'form-actions' }, add, edit),
      message, failure,
      el('div', { class: 'sub-tools' }, filter, countEl, selectVisible, clear),
      groups.length < segs.length ? el('label', { class: 'sub-raw' }, raw, ' Show all cues, including repeats') : null,
      list);
  };

  fetchBtn.addEventListener('click', inspect);
  urlInput.addEventListener('input', () => {
    status.hidden = true;
    result.replaceChildren();
  });
  urlInput.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter') { ev.preventDefault(); inspect(); }
  });

  strip.inspect = inspect;
  strip.current = () => current;
  return strip;
}

function videoSummary(data, onApply) {
  const c = data?.credits || {};
  const videoUrl = safeUrl(data?.url) || youtubeWatchUrl(data);
  const channelUrl = safeUrl(data?.channel_url);
  const archiveUrl = safeUrl(c.archive_url);
  const credits = [
    ['Poet', c.poet],
    ['Performer', c.performer ? [c.performer, data.performer_source ? ` (from ${data.performer_source})` : ''] : 'Uncredited · you can still save'],
  ].filter(([, v]) => v);
  const rows = [
    ['Channel', data?.channel ? (channelUrl ? el('a', { href: channelUrl, target: '_blank', rel: 'noopener noreferrer', text: data.channel }) : data.channel) : null],
    ['Duration', data?.duration_label || (Number.isFinite(data?.duration_ms) ? fmtSeconds(data.duration_ms / 1000) : null)],
    ['Translator', c.translator],
    ['Location', c.location],
    ['Recorded', c.recorded_date],
    ['Archive', archiveUrl ? el('a', { href: archiveUrl, target: '_blank', rel: 'noopener noreferrer', text: archiveUrl }) : null],
    ['Subtitles', Array.isArray(data?.subtitle_languages) && data.subtitle_languages.length ? data.subtitle_languages.join(' · ') : 'none found'],
  ].filter(([, v]) => v);
  return el('div', { class: 'yt-summary' },
    el('p', { class: 'yt-title' },
      videoUrl ? el('a', { href: videoUrl, target: '_blank', rel: 'noopener noreferrer', text: data?.title || videoUrl }) : (data?.title || 'Untitled video')),
    el('dl', {}, credits.map(([k, v]) => [el('dt', { text: k }), el('dd', {}, v)])),
    el('details', { open: !data.segments?.length },
      el('summary', { text: 'Video details & description' }),
      el('dl', {}, rows.map(([k, v]) => [el('dt', { text: k }), el('dd', {}, v)])),
      data.description ? el('p', { class: 'yt-desc', text: data.description }) : null,
      el('button', { type: 'button', class: 'btn', text: 'Use video details in form', onclick: onApply })));
}

function revealForm(form) {
  const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  form.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  const target = form.elements.namedItem('hindi_lines');
  if (target) setTimeout(() => target.focus({ preventScroll: true }), reduce ? 0 : 450);
}

async function renderCapture(main, { params } = {}) {
  const roman = el('textarea', {
    name: 'roman_lines', class: 'roman-input', rows: '2', spellcheck: 'false',
    placeholder: 'Chadariya jheeni re jheeni…',
  });
  const urdu = el('textarea', { name: 'urdu_lines', class: 'urdu-input', dir: 'rtl', lang: 'ur', rows: '2', placeholder: 'اہلِ دیر و حرم رہ گئے' });
  const hindi = el('textarea', { name: 'hindi_lines', class: 'hindi-input', dir: 'ltr', lang: 'hi', rows: '2', placeholder: 'चदरिया झीनी रे झीनी…' });
  const motifsInput = el('input', { type: 'text', name: 'motifs', placeholder: 'dair-o-haram, fana, aaina' });
  const motifPicks = el('div', { class: 'motif-picks', 'aria-label': 'Pick existing motifs' });
  const errorP = el('p', { class: 'form-error', role: 'alert', hidden: true });
  const submitBtn = el('button', { type: 'submit', class: 'btn primary', text: 'Keep in my Bayāz' });

  const form = el('form', { class: 'capture-form', autocomplete: 'off' },
    el('div', { class: 'page' },
      field('Devanagari', hindi, { help: 'Enter the verse in at least one script. Keep the original line breaks.' }),
      field('Roman', roman),
      field('English meaning (optional)', el('textarea', { name: 'literal', rows: '2' })),
      field('Urdu script (optional)', urdu),
      el('div', { class: 'field-row' },
        field('Poet', el('input', { type: 'text', name: 'poet_name', list: 'poet-names', placeholder: 'e.g. Mirza Ghalib, Kabir' })),
        field('Recording performer', el('input', { type: 'text', name: 'recording_performer', placeholder: 'who sang it' }))),
      el('div', { class: 'field-row' },
        field('Recording URL', el('input', { type: 'url', name: 'recording_url', placeholder: 'https://youtube.com/…' })),
        field('Timestamp', el('input', { type: 'text', name: 'timestamp', placeholder: '14:20 or 14m20s' }))),
      field('Personal note', el('textarea', { name: 'personal_note', rows: '2', placeholder: 'What did you hear in it?' })),

      el('details', { class: 'capture-more' },
        el('summary', { text: 'Sources, themes and interpretations' }),
        el('div', { class: 'group' },
          el('p', { class: 'group-title', text: 'Attribution & source' }),
          el('div', { class: 'field-row' },
            field('Attribution status', selectOf('attribution_status', [['', '— not sure —'], ['accepted', 'accepted'], ['supported', 'supported'], ['suggested', 'suggested'], ['disputed', 'disputed']], '')),
            field('Reading kind', selectOf('reading_kind', [['', '— default —'], ['published', 'published'], ['performed', 'performed (as sung)'], ['remembered', 'remembered']], ''))),
          el('div', { class: 'field-row' },
            field('Source title', el('input', { type: 'text', name: 'source_title', placeholder: 'e.g. Diwan-e-Ghalib, Ajab Shahar' })),
            field('Source URL', el('input', { type: 'url', name: 'source_url', placeholder: 'https://…' })))),
        el('div', { class: 'group' },
          el('p', { class: 'group-title', text: 'Work' }),
          el('div', { class: 'field-row' },
            field('Work title', el('input', { type: 'text', name: 'work_title', placeholder: 'Title of the poem' })),
            field('Refrain (radif)', el('input', { type: 'text', name: 'radif', placeholder: 'e.g. hai / ہے' })))),
        el('div', { class: 'group' },
          el('p', { class: 'group-title', text: 'Motifs' }),
          field('Motifs', motifsInput, { help: 'Comma-separated, or tap below.' }),
          motifPicks),
        el('div', { class: 'group' },
          el('p', { class: 'group-title', text: 'Meanings' }),
          field('Spiritual love', el('textarea', { name: 'haqiqi', rows: '2' })),
          field('Romantic love', el('textarea', { name: 'majazi', rows: '2' }))),
        el('div', { class: 'group' },
          el('p', { class: 'group-title', text: 'Recording role' }),
          field('Role in this recording', selectOf('occurrence_role', [['', '— default (base) —'], ['base', 'base'], ['girah', 'Inserted verse'], ['repetition', 'Repetition'], ['improv', 'Improvisation']], '')))),

      el('div', { class: 'capture-submit' }, submitBtn,
        el('span', { class: 'hint', text: 'Ctrl/⌘ + Enter to save' })),
      errorP),
    poetDatalist());

  form.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) { ev.preventDefault(); form.requestSubmit(); }
  });

  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    errorP.hidden = true;
    const data = new FormData(form);
    const romanLines = asLines(fd(data, 'roman_lines'));
    const urduLines = asLines(fd(data, 'urdu_lines'));
    const hindiLines = asLines(fd(data, 'hindi_lines'));
    if (!romanLines.length && !urduLines.length && !hindiLines.length) {
      errorP.textContent = 'Write the verse first — in Devanagari, Roman or Urdu script.';
      errorP.hidden = false;
      hindi.focus();
      return;
    }
    const ts = fd(data, 'timestamp');
    if (ts && parseTimestamp(ts) === null) { errorP.textContent = 'Timestamp should look like 14:20, 1:02:03 or 14m20s.'; errorP.hidden = false; return; }
    const motifs = fd(data, 'motifs').split(/[,\n]/).map((m) => m.trim().replace(/^#/, '')).filter(Boolean);
    const body = compact({
      roman_lines: romanLines,
      urdu_lines: urduLines,
      hindi_lines: hindiLines,
      poet_name: fd(data, 'poet_name'),
      attribution_status: fd(data, 'attribution_status'),
      source_title: fd(data, 'source_title'),
      source_url: fd(data, 'source_url'),
      work_title: fd(data, 'work_title'),
      radif: fd(data, 'radif'),
      reading_kind: fd(data, 'reading_kind'),
      literal: fd(data, 'literal'),
      majazi: fd(data, 'majazi'),
      haqiqi: fd(data, 'haqiqi'),
      personal_note: fd(data, 'personal_note'),
      motifs: [...new Set(motifs)],
      recording_performer: fd(data, 'recording_performer'),
      recording_url: fd(data, 'recording_url'),
      recording_title: inspector.current()?.url === fd(data, 'recording_url') ? inspector.current().title : null,
      timestamp: ts,
      occurrence_role: fd(data, 'occurrence_role'),
    });
    // The backend accepts an empty roman_lines when another script is present.
    if (!body.roman_lines) body.roman_lines = [];
    submitBtn.disabled = true;
    submitBtn.textContent = 'Keeping…';
    try {
      const verse = await api('/capture', { method: 'POST', body });
      cache.motifs = null; cache.poets = null;
      toast('Kept in your Bayāz.');
      if (verse?.id !== undefined) go(`#/verse/${encodeURIComponent(verse.id)}${body.recording_title ? '?authors=1' : ''}`);
      else { form.reset(); hindi.focus(); }
    } catch (err) {
      errorP.textContent = err.message;
      errorP.hidden = false;
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Keep in my Bayāz';
    }
  });

  const ytUrl = params?.get('yt') || '';
  const inspector = youtubeInspector(form, { initialUrl: ytUrl });

  main.replaceChildren(
    el('header', { class: 'view-head' },
      el('h1', { class: 'view-title', text: 'Capture' }),
      el('p', { class: 'view-sub', text: 'Catch the verse while it is still ringing — details can wait.' })),
    inspector,
    form);

  if (ytUrl && safeUrl(ytUrl)) inspector.inspect();
  else hindi.focus();

  loadMotifs().then((motifs) => motifs.forEach((m) => {
    const slug = m.slug || m.label;
    motifPicks.append(el('button', {
      type: 'button', class: 'chip', text: `#${motifLabel(m)}`,
      onclick: (ev) => {
        const current = motifsInput.value.split(',').map((s) => s.trim().replace(/^#/, '')).filter(Boolean);
        const has = current.includes(slug);
        const next = has ? current.filter((s) => s !== slug) : [...current, slug];
        motifsInput.value = next.join(', ');
        ev.currentTarget.setAttribute('aria-pressed', String(!has));
      },
    }));
  })).catch(() => { /* free-text motifs still work */ });
}

/* ========================================================================
   Chrome: theme, export links, keyboard
   ======================================================================== */

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const btn = document.getElementById('theme-toggle');
  if (btn) {
    btn.querySelector('.theme-glyph').textContent = theme === 'dark' ? '☀' : '☾';
    btn.setAttribute('aria-label', theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
  }
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#15140f' : '#f6f0e2');
}

function initChrome() {
  applyTheme(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');
  document.getElementById('theme-toggle')?.addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    store.set('bayaz.theme', next);
  });

  const toggle = document.getElementById('urdu-toggle');
  toggle.setAttribute('aria-pressed', String(document.documentElement.classList.contains('show-urdu')));
  toggle.addEventListener('click', () => {
    const visible = document.documentElement.classList.toggle('show-urdu');
    toggle.setAttribute('aria-pressed', String(visible));
    store.set('bayaz.urdu', visible ? 'visible' : 'hidden');
  });

  // Export links honour a configured API base.
  document.querySelectorAll('[data-export]').forEach((a) => {
    a.setAttribute('href', `${API_BASE}/api/export/${a.dataset.export}`);
    a.addEventListener('click', () => a.closest('details')?.removeAttribute('open'));
  });

  // Close the export menu on outside click.
  document.addEventListener('click', (ev) => {
    const menu = document.querySelector('.export-menu');
    if (menu?.open && !menu.contains(ev.target)) menu.removeAttribute('open');
  });

  document.addEventListener('keydown', (ev) => {
    const t = ev.target;
    const typing = t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

    if (ev.key === '/' && !typing && !ev.metaKey && !ev.ctrlKey && !ev.altKey) {
      ev.preventDefault();
      const search = document.getElementById('library-search');
      if (search) search.focus();
      else go('#/library?focus=1');
      return;
    }

    if (ev.key === 'Escape') {
      let closed = false;
      document.querySelectorAll('details.inline-form[open], details.export-menu[open]').forEach((d) => { d.open = false; closed = true; });
      document.querySelectorAll('[data-closable="gloss"]').forEach((w) => {
        if (w.querySelector('.gloss')) { w.closeGloss?.(); closed = true; }
      });
      if (closed && typing) t.blur();
      else if (!closed && typing && t.id === 'library-search' && t.value) { t.value = ''; t.dispatchEvent(new Event('input')); }
    }
  });
}

initChrome();
window.addEventListener('hashchange', route);
route();
