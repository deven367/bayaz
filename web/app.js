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

/** Safe replacement for Element.replaceChildren that drops null/false/undefined instead of rendering "null". */
function setChildren(node, ...children) {
  node.replaceChildren();
  return append(node, children);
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

const cache = { motifs: null, poets: null, recordingByVideo: new Map() };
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
  if (['commentary', 'sharah', 'tashreeh'].includes(key)) return 'commentary';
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
   Verse text: readings, partial quotes and inline lughat
   ======================================================================== */

const SCRIPTS = ['hi', 'roman', 'ur'];
const LANG_NAMES = {
  ur: 'Urdu', hi: 'Hindi', pa: 'Punjabi', fa: 'Persian', awa: 'Awadhi', bra: 'Braj', sd: 'Sindhi',
  ar: 'Arabic', en: 'English', bn: 'Bengali', raj: 'Rajasthani', skr: 'Saraiki', ks: 'Kashmiri',
};
const langName = (code) => (code ? LANG_NAMES[code] || String(code) : '');

function langBadge(code) {
  return code ? el('span', { class: 'badge tag lang', title: `Language · ${langName(code)}`, text: langName(code) }) : null;
}

function tagBadge(text, cls = '', title = null) {
  return el('span', { class: `badge tag ${cls}`.trim(), title, text });
}

const ROLE_SHORT = { matla: 'Matla', maqta: 'Maqta', 'husn-e-matla': 'Husn-e-matla', husn_e_matla: 'Husn-e-matla' };
const QUIET_ROLES = new Set(['body', 'sher', 'base', '']);
function roleBadge(role) {
  if (!role || QUIET_ROLES.has(role)) return null;
  return tagBadge(ROLE_SHORT[role] || titleCase(role), `role role-${role}`, ROLE_LABEL[role] || null);
}

/** "2006-11" → "Nov 2006"; full dates via fmtDate. */
function fmtWhen(raw) {
  if (!raw) return '';
  const ym = /^(\d{4})-(\d{2})$/.exec(String(raw));
  if (ym) return new Date(Number(ym[1]), Number(ym[2]) - 1, 1).toLocaleDateString(undefined, { month: 'short', year: 'numeric' });
  if (/^\d{4}$/.test(String(raw))) return String(raw);
  return fmtDate(raw);
}

/** A reading's lines per script, indexed by line_no - 1 (holes allowed). Accepts
 *  `lines: [{ line_no, script, text }]`, summary `lines: { hi: [...] }` or `<script>_lines`. */
function readingMap(r) {
  const out = { hi: [], roman: [], ur: [] };
  if (!r) return out;
  if (Array.isArray(r.lines)) {
    for (const l of r.lines) {
      if (!l || !out[l.script] || !String(l.text ?? '').trim()) continue;
      out[l.script][Math.max(1, Number(l.line_no) || 1) - 1] = String(l.text);
    }
  } else if (r.lines && typeof r.lines === 'object') {
    for (const s of SCRIPTS) out[s] = asLines(r.lines[s]);
  }
  for (const s of SCRIPTS) {
    if (!out[s].length) out[s] = asLines(r[SCRIPT_KEYS[s]]);
  }
  if (!SCRIPTS.some((s) => out[s].length)) {
    const first = summaryLines(r);
    if (first.hindi) out.hi = [first.hindi];
    if (first.roman) out.roman = [first.roman];
    if (first.urdu) out.ur = [first.urdu];
  }
  return out;
}

const lineTotal = (r) => { const m = readingMap(r); return Math.max(0, ...SCRIPTS.map((s) => m[s].length)); };

function presentLines(r) {
  const m = readingMap(r);
  const set = new Set();
  for (const s of SCRIPTS) m[s].forEach((t, i) => { if (t) set.add(i + 1); });
  return [...set].sort((a, b) => a - b);
}

/**
 * How much of a verse was sung here. A quote is partial when the verse is marked partial
 * or the occurrence sang fewer lines than the fullest reading. `full` completes it.
 */
function quoteShape(verse, occ = null) {
  const readings = Array.isArray(verse?.readings) ? verse.readings : [];
  const preferred = preferredReading(verse);
  let full = preferred;
  for (const r of readings) if (!full || lineTotal(r) > lineTotal(full)) full = r;
  const fullCount = lineTotal(full);
  const short = (r) => r && lineTotal(r) < fullCount;

  let sung = occ ? readings.find((r) => r.id === occ.reading_id) || null : null;
  if (!occ && verse?.completeness === 'partial') {
    const heard = new Set((verse.recordings || []).map((x) => x.reading_id));
    sung = readings.find((r) => heard.has(r.id) && short(r)) || readings.find((r) => r.kind === 'performed' && short(r)) || null;
  }
  let lines = sung ? presentLines(sung) : null;
  const declared = Number.isFinite(occ?.sung_lines) ? occ.sung_lines : null;
  if (declared !== null) {
    const base = lines?.length ? lines : Array.from({ length: fullCount }, (_, i) => i + 1);
    lines = base.slice(0, Math.max(1, declared));
  }
  const partial = verse?.completeness === 'partial' || Boolean(lines && lines.length < fullCount);
  if (partial && !lines) lines = presentLines(full);
  return {
    full,
    sung: sung || full,
    partial,
    sungSet: partial ? new Set(lines) : null,
    sungCount: partial ? lines.length : null,
    fullCount,
    completes: partial && fullCount > lines.length,
  };
}

function partialLabel(shape) {
  if (!shape?.partial) return '';
  const n = shape.sungCount;
  return shape.completes ? `Partial · ${n}/${shape.fullCount} lines sung` : `Partial · ${n} ${n === 1 ? 'line' : 'lines'} sung`;
}

function partialBadge(shape) {
  return shape?.partial ? tagBadge(partialLabel(shape), 'partial', 'Only part of this verse was sung; the rest is completed from the published text') : null;
}

/** Spans for one printed line; borrows marks from a reading with the identical line. */
function spansFor(verse, reading, script, lineNo, text) {
  const all = Array.isArray(verse?.lexeme_spans) ? verse.lexeme_spans : [];
  if (!all.length || !text) return [];
  const own = all.filter((s) => s.reading_id === reading?.id && s.script === script && s.line_no === lineNo);
  if (own.length) return own;
  const twins = new Set((verse.readings || [])
    .filter((r) => r.id !== reading?.id && readingMap(r)[script]?.[lineNo - 1] === text)
    .map((r) => r.id));
  return all.filter((s) => twins.has(s.reading_id) && s.script === script && s.line_no === lineNo);
}

/** [start, end] in code points for a span, re-found by its text when offsets drift. */
function alignSpan(chars, span) {
  const start = Number(span.start_char), end = Number(span.end_char);
  if (Number.isInteger(start) && Number.isInteger(end) && end > start && end <= chars.length) {
    if (!span.text || chars.slice(start, end).join('') === span.text) return [start, end];
  }
  if (!span.text) return null;
  const text = chars.join('');
  const idx = text.indexOf(span.text);
  if (idx < 0) return null;
  const s = Array.from(text.slice(0, idx)).length;
  return [s, s + Array.from(span.text).length];
}

/** A line with lughat words marked: interactive dotted words, or a quiet highlight. */
function markedLine(text, spans, { interactive = false, focus = null } = {}) {
  if (!spans?.length) return [text];
  const chars = Array.from(text);
  const ranges = spans.map((s) => ({ s, r: alignSpan(chars, s) })).filter((x) => x.r).sort((a, b) => a.r[0] - b.r[0]);
  const out = [];
  let pos = 0;
  for (const { s, r: [a, b] } of ranges) {
    if (a < pos) continue;
    if (a > pos) out.push(chars.slice(pos, a).join(''));
    const word = chars.slice(a, b).join('');
    if (interactive && s.lexeme_id) {
      out.push(el('span', {
        class: `lx${focus === s.lexeme_id ? ' active' : ''}`, role: 'button', tabindex: '0',
        dataset: { lexeme: s.lexeme_id },
        title: [s.headword_roman, s.gloss].filter(Boolean).join(' — ') || null,
        text: word,
      }));
    } else {
      out.push(el('mark', { class: 'lx-hit', text: word }));
    }
    pos = b;
  }
  if (pos < chars.length) out.push(chars.slice(pos).join(''));
  return out;
}

/**
 * The full couplet in Devanagari, Roman and (optional) Urdu script. In a partial quote the
 * sung lines stay in ink and the rest is completed from the published reading in muted italic.
 * `reading` forces one reading (with word diff against `against`).
 */
function coupletView(verse, { occ = null, shape = null, reading = null, against = null, interactive = false, focus = null, size = '' } = {}) {
  shape = shape || quoteShape(verse, occ);
  const usePartial = shape.partial && !reading;
  const display = reading || (usePartial || occ ? shape.sung : preferredReading(verse)) || shape.full;
  const dMap = readingMap(display), fMap = readingMap(shape.full);
  const aMap = against ? readingMap(against) : null;
  let completed = false;

  const block = (script, cls, lang, optional) => {
    const total = usePartial ? Math.max(dMap[script].length, fMap[script].length) : dMap[script].length;
    const lines = [];
    for (let n = 1; n <= total; n++) {
      const sung = !usePartial || shape.sungSet.has(n);
      let text, src;
      if (sung && dMap[script][n - 1]) { text = dMap[script][n - 1]; src = display; }
      else { text = fMap[script][n - 1]; src = shape.full; }
      if (!text) continue;
      if (!sung) completed = true;
      const content = aMap
        ? lineNodes(text, aMap[script][n - 1] ?? '')
        : markedLine(text, spansFor(verse, src, script, n, text), { interactive, focus });
      lines.push(el('span', { class: `misra${sung ? '' : ' completed'}`, title: sung ? null : 'Not sung here · completed from the published text' }, content));
    }
    if (!lines.length) return null;
    return el('div', { class: `${cls}-block ${cls}${optional ? ' optional-urdu' : ''}`, lang, dir: script === 'ur' ? 'rtl' : 'ltr' }, lines);
  };

  const hi = block('hi', 'hindi', 'hi', false);
  const ro = block('roman', 'roman', dMap.ur.length || fMap.ur.length ? 'ur-Latn' : 'hi-Latn', false);
  const ur = block('ur', 'urdu', 'ur', Boolean(hi || ro));
  if (!hi && !ro && !ur) return el('p', { class: 'couplet-empty', text: 'No reading recorded for this verse yet.' });
  return el('div', { class: `couplet${size ? ` ${size}` : ''}` }, hi, ro, ur,
    completed ? el('p', { class: 'completed-note', text: 'completed from published text' }) : null);
}

/** Compact full couplet for cards (summary `lines`), with optional highlighted spans. */
function cardCouplet(v, spans = null) {
  const map = readingMap(v);
  const block = (script, cls, lang, optional) => {
    const lines = map[script].map((text, i) => (text ? el('span', { class: 'misra' },
      spans ? markedLine(text, spans.filter((s) => s.script === script && s.line_no === i + 1)) : text) : null)).filter(Boolean);
    return lines.length ? el('div', { class: `${cls}${optional ? ' optional-urdu' : ''}`, lang, dir: script === 'ur' ? 'rtl' : 'ltr' }, lines) : null;
  };
  const hi = block('hi', 'hindi', 'hi', false);
  const ro = block('roman', 'roman', 'hi-Latn', false);
  const ur = block('ur', 'urdu', 'ur', Boolean(hi || ro));
  return el('div', { class: 'card-couplet' }, hi, ro, ur);
}

function verseHref(v) {
  const id = encodeURIComponent(v.id);
  const work = v.work_id || v.work?.id;
  return work ? `#/work/${encodeURIComponent(work)}?verse=${id}` : `#/verse/${id}`;
}

/** A full-couplet verse card (both misras), poet, poem, language and recording mark. */
function verseCard(v, { spans = null, match_kind = null, matched_text = null } = {}) {
  if (!v) return null;
  const poet = poetOf(v);
  const workTitle = v.work_title || v.work?.title;
  const status = attributionOf(v);
  const recs = Number(v.recording_count) || 0;
  return el('li', { class: 'verse-card' },
    el('a', { href: verseHref(v) },
      cardCouplet(v, spans),
      v.literal ? el('p', { class: 'summary-meaning', text: v.literal }) : null,
      el('div', { class: 'item-meta' },
        poet ? el('span', { class: 'by', text: poet }) : el('span', { class: 'by muted', text: 'Poet unknown' }),
        status === 'disputed' || status === 'suggested' ? statusBadge(status) : null,
        workTitle ? el('span', { text: `· ${workTitle}${Number.isFinite(v.position) ? ` · ${v.position}` : ''}` }) : null,
        langBadge(v.language),
        v.completeness === 'partial' ? tagBadge('Partial', 'partial') : null,
        recs ? el('span', { class: 'rec-mark', title: `${recs} ${recs === 1 ? 'recording' : 'recordings'}`, text: `▶ ${recs}` }) : null,
        v.dil_count ? el('span', { class: 'mono', title: 'Hearts given', text: `♥ ${v.dil_count}` }) : null,
        match_kind ? el('span', { class: 'badge match', title: 'Why this verse matched', text: String(match_kind).replace(/_/g, '-') }) : null,
        matched_text && !SCRIPTS.some((s) => readingMap(v)[s].includes(matched_text)) ? el('span', { class: 'matched', text: `“${matched_text}”` }) : null)));
}

/* ========================================================================
   Router
   ======================================================================== */

const routes = {
  today: renderToday,
  work: renderWork,
  recording: renderRecording,
  verse: renderVerse,
  poet: renderPoet,
  word: renderWord,
  library: renderLibrary,
  lughat: renderLughat,
  channels: renderChannels,
  stats: renderStats,
  capture: renderCapture,
};
const NAV_OF = { work: 'library', recording: 'library', verse: 'library', poet: 'library', word: 'lughat' };
const WIDE_VIEWS = new Set(['today', 'work', 'recording', 'verse']);

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, '');
  const [path, query = ''] = raw.split('?');
  const parts = path.split('/').filter(Boolean);
  let arg = null;
  if (parts[1]) {
    try { arg = decodeURIComponent(parts[1]); } catch { arg = parts[1]; }
  }
  return { view: parts[0] || 'today', arg, params: new URLSearchParams(query) };
}

/* Page lifetimes: timers, docked players and body classes a view must undo when it leaves. */
const pageCleanups = [];
function onLeave(fn) { pageCleanups.push(fn); }
function runCleanups() {
  while (pageCleanups.length) {
    try { pageCleanups.pop()(); } catch { /* keep leaving */ }
  }
}

let routeToken = 0;
async function route() {
  const { view, arg, params } = parseHash();
  const known = Boolean(routes[view]);
  const render = routes[view] || renderToday;
  const navKey = NAV_OF[view] || (known ? view : 'today');
  document.querySelectorAll('[data-nav]').forEach((a) => {
    if (a.dataset.nav === navKey) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  document.querySelector('.export-menu')?.removeAttribute('open');
  runCleanups();
  const token = ++routeToken;
  const main = $main();
  main.classList.toggle('wide', WIDE_VIEWS.has(known ? view : 'today'));
  setChildren(main, loading());
  const isCurrent = () => token === routeToken;
  try {
    await render(main, { arg, params, isCurrent });
  } catch (err) {
    if (isCurrent()) setChildren(main, errorState(err, route));
  }
  if (isCurrent() && !params.has('keep-scroll')) window.scrollTo({ top: 0 });
}

function go(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

/** Swap the URL without a new history entry, then render it. */
function redirect(hash) {
  history.replaceState(null, '', hash);
  route();
}

/* ========================================================================
   Pattern B reader · continuous spine + Verse Dive
   (sticky side panel ≥ 840px, slide-up bottom sheet below)
   ======================================================================== */

const reduceMotion = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
const isSheetLayout = () => !window.matchMedia?.('(min-width: 840px)').matches;
let activeReader = null;

/**
 * entries: [{ key, verse, occ?, today? }]. buildRow(entry) returns the spine node.
 * hashFor(entry) keeps the URL on the selected verse; jumpFor(entry) returns a play control.
 */
function createReader({ entries, buildRow, hashFor = null, jumpFor = null, onSelect = null, extras = {}, openAuthors = null }) {
  const byKey = new Map(entries.map((e) => [e.key, e]));
  let order = entries.map((e) => e.key);
  const rows = new Map();
  const top = el('div', { class: 'dive-top' });
  const body = el('div', { class: 'dive-body' });
  const dive = el('aside', { class: 'dive', id: 'verse-dive', 'aria-label': 'Verse Dive', tabindex: '-1' },
    el('button', {
      type: 'button', class: 'dive-handle', 'aria-label': 'Collapse the Verse Dive', title: 'Collapse',
      onclick: () => reader.closeSheet(),
    }, el('span', { class: 'grip', 'aria-hidden': 'true' })),
    top, body);
  const peek = el('button', {
    type: 'button', class: 'dive-peek', hidden: true, 'aria-controls': 'verse-dive',
    onclick: () => reader.openSheet(),
  }, '▴ Verse Dive');
  const state = {
    key: null, lexeme: null, workbench: Boolean(openAuthors), openAuthors,
    research: new Map(), reading: new Map(), visited: new Set(), timer: null,
  };

  const mark = (key, on) => {
    const node = rows.get(key);
    if (!node) return;
    node.classList.toggle('selected', on);
    if (on) node.setAttribute('aria-current', 'true');
    else node.removeAttribute('aria-current');
  };

  const scrollBodyTo = (selector) => requestAnimationFrame(() => {
    const target = selector && body.querySelector(selector);
    if (target) body.scrollTo({ top: Math.max(0, target.offsetTop - 10), behavior: reduceMotion() ? 'auto' : 'smooth' });
  });

  const draw = ({ keepScroll = false } = {}) => {
    const entry = byKey.get(state.key);
    if (!entry) return;
    const y = body.scrollTop;
    setChildren(top, diveBar(entry, reader));
    setChildren(body, verseDive(entry, reader));
    body.scrollTop = keepScroll ? y : 0;
  };

  const scheduleVisit = (verse) => {
    clearTimeout(state.timer);
    if (!verse?.id || state.visited.has(verse.id)) return;
    state.timer = setTimeout(() => {
      state.visited.add(verse.id);
      api(`/verses/${encodeURIComponent(verse.id)}/visit`, { method: 'POST' }).catch(() => { /* a missed visit is harmless */ });
    }, 8000);
  };

  const reader = {
    dive, peek, rows, state, extras, entries,
    get order() { return order; },
    entry: (key) => byKey.get(key),
    current: () => byKey.get(state.key),
    jumpFor: (entry) => (jumpFor ? jumpFor(entry) : null),

    row(entry) {
      const node = buildRow(entry, reader);
      node.dataset.key = entry.key;
      node.classList.add('spine-row');
      if (!node.hasAttribute('tabindex')) node.tabIndex = 0;
      rows.set(entry.key, node);
      if (entry.key === state.key) { node.classList.add('selected'); node.setAttribute('aria-current', 'true'); }
      return node;
    },

    select(key, { lexeme = null, scroll = false, sheet = true, anchor = null, focus = false, sync = true } = {}) {
      const entry = byKey.get(key);
      if (!entry) return;
      const changed = state.key !== key;
      if (state.key) mark(state.key, false);
      state.key = key;
      state.lexeme = lexeme;
      mark(key, true);
      draw({ keepScroll: !changed });
      if (sheet) reader.openSheet();
      if (scroll) reader.scrollToRow(key);
      else if (sheet && isSheetLayout()) {
        // Keep the tapped verse visible above the sheet.
        requestAnimationFrame(() => {
          const node = rows.get(key);
          const dock = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--dock')) || 0;
          const sheetTop = window.innerHeight - dock - dive.offsetHeight; // resting top, ignoring the slide-in transform
          if (node && node.getBoundingClientRect().top > sheetTop - 40) reader.scrollToRow(key);
        });
      }
      if (lexeme) scrollBodyTo(`.lex-card[data-lexeme="${CSS.escape(lexeme)}"]`);
      else if (anchor) scrollBodyTo(`[data-anchor="${CSS.escape(anchor)}"]`);
      if (focus) dive.focus({ preventScroll: true });
      if (hashFor && sync) history.replaceState(null, '', hashFor(entry));
      scheduleVisit(entry.verse);
      onSelect?.(entry);
    },

    focusLexeme(id) {
      state.lexeme = id;
      draw({ keepScroll: true });
      scrollBodyTo(`.lex-card[data-lexeme="${CSS.escape(id)}"]`);
    },

    step(delta) {
      const i = order.indexOf(state.key);
      const next = order[i < 0 ? 0 : i + delta];
      if (next) reader.select(next, { scroll: true });
    },

    setOrder(keys) {
      order = keys.filter((k) => byKey.has(k));
      if (state.key && !order.includes(state.key) && order.length) reader.select(order[0], { sheet: false, scroll: false });
      else draw({ keepScroll: true });
    },

    scrollToRow(key) {
      const node = rows.get(key);
      if (node) node.scrollIntoView({ block: isSheetLayout() ? 'start' : 'center', behavior: reduceMotion() ? 'auto' : 'smooth' });
    },

    openSheet() {
      dive.classList.add('open');
      document.body.classList.add('sheet-open');
      peek.hidden = true;
    },

    closeSheet() {
      dive.classList.remove('open');
      document.body.classList.remove('sheet-open');
      peek.hidden = !state.key;
      if (isSheetLayout() && dive.contains(document.activeElement)) peek.focus();
    },

    isSheetOpen: () => dive.classList.contains('open'),

    redraw: () => draw({ keepScroll: true }),

    async reloadVerse(verseId, message) {
      const fresh = await api(`/verses/${encodeURIComponent(verseId)}`);
      if (!dive.isConnected) return fresh;
      for (const e of entries) {
        if (e.verse?.id !== verseId) continue;
        e.verse = fresh;
        const old = rows.get(e.key);
        if (old) old.replaceWith(reader.row(e));
      }
      draw({ keepScroll: true });
      if (message) toast(message);
      return fresh;
    },

    /** Click a verse to dive into it; click an underlined word to open its gloss. */
    bindSpine(container) {
      container.addEventListener('click', (ev) => {
        const t = ev.target;
        if (!(t instanceof Element)) return;
        const lx = t.closest('.lx');
        if (!lx && t.closest('a, button, input, select, textarea, summary, label')) return;
        const node = t.closest('[data-key]');
        if (!node || !container.contains(node)) return;
        if (!lx && String(window.getSelection?.() || '').trim()) return; // let readers select text
        reader.select(node.dataset.key, { lexeme: lx?.dataset.lexeme || null });
      });
      container.addEventListener('keydown', (ev) => {
        if (ev.key !== 'Enter' && ev.key !== ' ') return;
        const t = ev.target;
        if (!(t instanceof Element)) return;
        const lx = t.classList.contains('lx') ? t : null;
        const node = lx ? lx.closest('[data-key]') : (t.matches('[data-key]') ? t : null);
        if (!node) return;
        ev.preventDefault();
        reader.select(node.dataset.key, { lexeme: lx?.dataset.lexeme || null, focus: true });
      });
    },
  };

  activeReader = reader;
  onLeave(() => {
    clearTimeout(state.timer);
    document.body.classList.remove('sheet-open');
    if (activeReader === reader) activeReader = null;
  });
  return reader;
}

function readerLayout(reader, ...children) {
  return el('div', { class: 'reader' }, el('div', { class: 'reader-main' }, children), reader.dive, reader.peek);
}

/** Pick and show the first verse; opens the sheet only for an explicitly chosen verse. */
function startReader(reader, key, { explicit = false, lexeme = null } = {}) {
  const k = reader.entry(key) ? key : reader.order[0];
  if (!k) return;
  reader.select(k, { sheet: explicit, lexeme, sync: explicit });
  if (explicit) requestAnimationFrame(() => requestAnimationFrame(() => reader.scrollToRow(k)));
}

/* ---------- Verse Dive ------------------------------------------------- */

function diveBar(entry, reader) {
  const order = reader.order;
  const i = order.indexOf(entry.key);
  const label = i >= 0 ? `Verse ${i + 1} of ${order.length}` : 'Verse';
  return el('div', { class: 'dive-bar' },
    el('span', { class: 'dive-index', text: label }),
    langBadge(entry.verse?.language),
    el('span', { class: 'spacer' }),
    el('button', { type: 'button', class: 'btn ghost nav-btn', disabled: i <= 0, 'aria-label': 'Previous verse', onclick: () => reader.step(-1) }, '← Prev'),
    el('button', { type: 'button', class: 'btn ghost nav-btn', disabled: i < 0 || i >= order.length - 1, 'aria-label': 'Next verse', onclick: () => reader.step(1) }, 'Next →'),
    reader.jumpFor(entry),
    el('button', { type: 'button', class: 'dive-close', 'aria-label': 'Close the Verse Dive', title: 'Close', onclick: () => reader.closeSheet() }, '✕'));
}

function interpretationsByKind(verse) {
  const groups = { literal: [], commentary: [], haqiqi: [], majazi: [], personal: [], other: [] };
  for (const it of verse?.interpretations || []) groups[normKind(it.kind)].push(it);
  return groups;
}

function proseBlocks(items) {
  return items.map((it) => [
    el('p', { class: 'prose', text: it.body }),
    it.author ? el('p', { class: 'byline', text: `— ${it.author}` }) : null,
  ]);
}

function diveSection(title, cls, ...children) {
  return el('section', { class: `dive-section ${cls}`.trim(), dataset: { anchor: cls } },
    el('h3', { class: 'dive-title' }, title), children);
}

function verseDive(entry, reader) {
  const { verse, occ } = entry;
  const shape = quoteShape(verse, occ);
  const groups = interpretationsByKind(verse);
  const out = [];

  const tags = [
    entry.today ? tagBadge('★ Today’s verse', 'today') : null,
    roleBadge(verse.role),
    ...(occ ? occurrenceBadges(occ, verse, shape) : [partialBadge(shape)]),
  ].filter(Boolean);
  if (tags.length) out.push(el('div', { class: 'dive-tags' }, tags));

  out.push(diveCouplet(entry, shape, reader));

  if (shape.partial) {
    out.push(el('p', { class: 'partial-note' }, shape.completes
      ? `Sung here: ${shape.sungCount} of ${shape.fullCount} lines. The rest of the couplet is completed from the published text, in muted italic.`
      : `Only ${shape.sungCount === 1 ? 'one line was' : `${shape.sungCount} lines were`} sung. Add the published completion in the Workbench below.`));
  }
  if (occ?.note) out.push(el('p', { class: 'occ-note', text: occ.note }));

  if (groups.literal.length) out.push(diveSection('Meaning', 'meaning', proseBlocks(groups.literal)));

  const sharah = [
    groups.commentary.length ? el('div', { class: 'sharah-commentary' }, proseBlocks(groups.commentary)) : null,
    groups.majazi.length || groups.haqiqi.length ? el('div', { class: 'sharah-pair' },
      groups.majazi.length ? el('div', { class: 'sharah-col' }, el('p', { class: 'meaning-label' }, 'Earthly ', el('em', { text: '(majazi)' })), proseBlocks(groups.majazi)) : null,
      groups.haqiqi.length ? el('div', { class: 'sharah-col' }, el('p', { class: 'meaning-label' }, 'Spiritual ', el('em', { text: '(haqiqi)' })), proseBlocks(groups.haqiqi)) : null) : null,
    groups.other.length ? el('div', {}, proseBlocks(groups.other)) : null,
  ].filter(Boolean);
  if (sharah.length) out.push(diveSection(['What the poet is saying ', el('em', { text: 'sharah' })], 'sharah', sharah));

  const bayaan = bayaanItems(entry, reader);
  if (bayaan.length) out.push(diveSection(['Spoken on stage ', el('em', { text: 'bayaan' })], 'bayaan', bayaan.map((b) => bayaanCard(b, entry, reader))));

  const lex = lexemeCards(verse, reader.state.lexeme);
  if (lex) out.push(diveSection(['Key words ', el('em', { text: 'lughat' })], 'lughat', lex));

  out.push(diveSection('Your margin', 'margin', marginBlock(verse)));
  out.push(onwardStrip(entry, reader));
  out.push(workbench(entry, shape, reader));
  return el('div', { class: 'dive-content' }, out);
}

/** Couplet with an As sung / As published switch (word diff) when there are several readings. */
function diveCouplet(entry, shape, reader) {
  const { verse, occ } = entry;
  const readings = Array.isArray(verse.readings) ? verse.readings : [];
  const holder = el('div', { class: 'dive-couplet' });
  const note = el('p', { class: 'diff-note' });
  const defaultId = (shape.partial || occ ? shape.sung : preferredReading(verse))?.id;
  let seg = null;

  const render = () => {
    const chosen = readings.find((r) => r.id === reader.state.reading.get(entry.key)) || null;
    const base = readings.find((r) => r.id === defaultId) || shape.full;
    const against = chosen ? (chosen.id === base?.id ? readings.find((r) => r.id !== chosen.id) : base) : null;
    setChildren(holder, coupletView(verse, { occ, shape, reading: chosen, against, interactive: !chosen, focus: reader.state.lexeme, size: 'large' }));
    setChildren(note);
    if (chosen && against) {
      append(note, ['Words marked ', el('mark', { class: 'diff', text: 'like this' }), ` differ from “${readingLabel(against, readings)}”.`]);
      if (chosen.source_label) append(note, [' Source: ', chosen.source_label, '.']);
    }
    seg?.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.id === (chosen?.id || defaultId))));
  };

  if (readings.length > 1) {
    seg = el('div', { class: 'segmented', role: 'group', 'aria-label': 'Choose a reading' },
      readings.map((r) => el('button', {
        type: 'button', dataset: { id: r.id }, 'aria-pressed': 'false', title: r.source_label || null,
        onclick: () => {
          if (r.id === defaultId) reader.state.reading.delete(entry.key);
          else reader.state.reading.set(entry.key, r.id);
          render();
        },
      }, readingLabel(r, readings))));
  }
  holder.addEventListener('click', (ev) => {
    const lx = ev.target instanceof Element ? ev.target.closest('.lx') : null;
    if (lx) reader.focusLexeme(lx.dataset.lexeme);
  });
  holder.addEventListener('keydown', (ev) => {
    const lx = ev.target instanceof Element ? ev.target.closest('.lx') : null;
    if (lx && (ev.key === 'Enter' || ev.key === ' ')) { ev.preventDefault(); reader.focusLexeme(lx.dataset.lexeme); }
  });
  render();
  return el('div', { class: 'dive-reading' }, holder, seg ? el('div', { class: 'reading-bar' }, seg) : null, seg ? note : null);
}

function bayaanItems(entry, reader) {
  const items = [];
  const seen = new Set();
  const add = (text, x) => {
    const key = String(text || '').trim();
    if (!key || seen.has(key)) return;
    seen.add(key);
    items.push({ text: key, ...x });
  };
  const { occ, verse } = entry;
  if (occ?.bayaan) add(occ.bayaan, { label: occ.bayaan_label, ms: occ.bayaan_ms, performer: reader.extras.performer, here: true });
  for (const r of verse.recordings || []) {
    if (r.bayaan) add(r.bayaan, { label: r.bayaan_label, ms: r.bayaan_ms, performer: r.performer, recordingId: r.recording_id, occurrenceId: r.occurrence_id, here: r.recording_id === reader.extras.recordingId });
  }
  return items;
}

function bayaanCard(b, entry, reader) {
  let play = null;
  if (b.here && reader.extras.playAt && Number.isFinite(b.ms)) {
    play = el('button', { type: 'button', class: 'btn ghost small', onclick: () => reader.extras.playAt(b.ms, entry) }, `▶ ${b.label || fmtSeconds(b.ms / 1000)}`);
  } else if (b.recordingId) {
    play = el('a', { class: 'small-link', href: `#/recording/${encodeURIComponent(b.recordingId)}${b.occurrenceId ? `?occ=${encodeURIComponent(b.occurrenceId)}` : ''}` }, `▶ ${b.label || 'Hear it'}`);
  }
  return el('figure', { class: 'bayaan-card' },
    el('blockquote', { text: b.text }),
    el('figcaption', {}, '🎙 ', b.performer || 'The qawwal', b.label ? ` · ${b.label}` : '', play ? ' ' : '', play));
}

function lexemeCards(verse, focus) {
  const seen = new Map();
  for (const lx of verse.lexemes || []) if (lx?.id && !seen.has(lx.id)) seen.set(lx.id, lx);
  for (const s of verse.lexeme_spans || []) {
    if (s.lexeme_id && !seen.has(s.lexeme_id)) {
      seen.set(s.lexeme_id, {
        id: s.lexeme_id, headword_roman: s.headword_roman, headword_ur: s.headword_ur, headword_hi: s.headword_hi,
        gloss: s.gloss, resonance: s.resonance, origin: s.origin,
      });
    }
  }
  if (!seen.size) return null;
  return el('ul', { class: 'lex-cards' }, [...seen.values()].map((lx) => el('li', {
    class: `lex-card${focus === lx.id ? ' active' : ''}`, dataset: { lexeme: lx.id },
  },
  el('div', { class: 'lex-head' }, headword(lx), lx.origin ? el('span', { class: 'badge', text: lx.origin }) : null),
  lx.gloss ? el('p', { class: 'lex-gloss', text: lx.gloss }) : null,
  lx.resonance ? el('p', { class: 'lex-res', text: lx.resonance }) : null,
  el('a', { class: 'small-link', href: `#/word/${encodeURIComponent(lx.id)}` }, 'Across poets →'))));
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
        verse.dil_count = count;
        label.textContent = `Love · ${count}`;
        btn.setAttribute('aria-pressed', 'true');
        toast('Kept close to the heart.');
      } catch (err) { toast(err.message, { error: true }); }
      finally { btn.disabled = false; }
    },
  }, el('span', { class: 'heart', 'aria-hidden': 'true', text: '♥' }), label);
  return btn;
}

/** ♥ and a one-line reflection; earlier dated notes stay folded until asked for. */
function marginBlock(verse) {
  const personal = () => interpretationsByKind(verse).personal
    .slice().sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
  const input = el('input', { type: 'text', name: 'body', placeholder: 'A line for your margin…', 'aria-label': 'Your reflection', autocomplete: 'off' });
  const saveBtn = el('button', { type: 'submit', class: 'btn', text: 'Keep' });
  const status = el('p', { class: 'form-ok', role: 'status', hidden: true });
  const earlier = el('div');

  const drawEarlier = () => {
    const notes = personal();
    if (!notes.length) { setChildren(earlier); return; }
    setChildren(earlier, el('details', { class: 'earlier-notes' },
      el('summary', { text: `${notes.length} earlier ${notes.length === 1 ? 'note' : 'notes'}` }),
      el('ul', { class: 'note-list' }, notes.map((n) => el('li', {},
        n.created_at ? el('span', { class: 'note-date', text: fmtDate(n.created_at) }) : null,
        el('p', { class: 'prose', text: n.body }))))));
  };

  const form = el('form', { class: 'margin-form' }, input, saveBtn);
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const body = input.value.trim();
    if (!body) { input.focus(); return; }
    saveBtn.disabled = true;
    status.hidden = true;
    try {
      const saved = await api(`/verses/${encodeURIComponent(verse.id)}/interpretations`, { method: 'POST', body: { kind: 'personal', body } });
      const note = saved && typeof saved === 'object' && saved.body ? saved : { kind: 'personal', body, created_at: new Date().toISOString() };
      verse.interpretations = [...(verse.interpretations || []), { created_at: new Date().toISOString(), ...note, kind: 'personal' }];
      input.value = '';
      status.className = 'form-ok';
      status.textContent = 'Kept in your Bayāz.';
      status.hidden = false;
      drawEarlier();
    } catch (err) {
      status.className = 'form-error';
      status.textContent = err.message;
      status.hidden = false;
    } finally { saveBtn.disabled = false; }
  });
  drawEarlier();
  return [el('div', { class: 'margin-row' }, dilButton(verse), form), status, earlier];
}

function onwardStrip(entry, reader) {
  const { verse } = entry;
  const links = [];
  const poet = verse.poet;
  if (poet?.id) links.push(el('a', { href: `#/poet/${encodeURIComponent(poet.id)}` }, poet.name));
  const work = verse.work;
  if (work?.id && work.id !== reader.extras.workId) {
    links.push(el('a', { href: `#/work/${encodeURIComponent(work.id)}?verse=${encodeURIComponent(verse.id)}` }, `The whole ${work.form || 'poem'}: ${work.title}`));
  }
  const seen = new Set();
  for (const r of verse.recordings || []) {
    if (!r.recording_id || seen.has(r.recording_id) || r.recording_id === reader.extras.recordingId) continue;
    seen.add(r.recording_id);
    links.push(el('a', { href: `#/recording/${encodeURIComponent(r.recording_id)}?occ=${encodeURIComponent(r.occurrence_id || '')}` },
      `▶ ${r.performer || 'Recording'}${r.timestamp_label ? ` · ${r.timestamp_label}` : ''}`));
  }
  for (const m of verse.motifs || []) {
    links.push(el('a', { class: 'motif', href: `#/library?motif=${encodeURIComponent(motifSlug(m))}` }, `#${motifLabel(m)}`));
  }
  return links.length ? el('nav', { class: 'onward', 'aria-label': 'Onward' }, el('span', { class: 'onward-label', text: 'Onward' }), links) : null;
}

/* ---------- Workbench (collapsed editing tools) ------------------------ */

const KIND_OPTIONS = [
  ['literal', 'Meaning (literal English)'], ['commentary', 'Sharah (commentary)'],
  ['majazi', 'Earthly love (majazi)'], ['haqiqi', 'Spiritual love (haqiqi)'], ['personal', 'Personal reflection'],
];
const KIND_LABEL = Object.fromEntries(KIND_OPTIONS);

function linesFromForm(data) {
  return {
    roman_lines: asLines(fd(data, 'roman_lines')),
    urdu_lines: asLines(fd(data, 'urdu_lines')),
    hindi_lines: asLines(fd(data, 'hindi_lines')),
  };
}

function scriptFields(prefill = null) {
  const m = prefill ? readingMap(prefill) : { hi: [], roman: [], ur: [] };
  const value = (s) => m[s].filter(Boolean).join('\n');
  return [
    field('Devanagari', el('textarea', { name: 'hindi_lines', class: 'hindi-input', lang: 'hi', rows: '2', value: value('hi') }),
      { help: 'At least one script. Keep the original line breaks.' }),
    field('Roman', el('textarea', { name: 'roman_lines', rows: '2', value: value('roman') })),
    field('Urdu script', el('textarea', { name: 'urdu_lines', class: 'urdu-input', dir: 'rtl', lang: 'ur', rows: '2', value: value('ur') })),
  ];
}

function wbSection(title, ...children) {
  return el('section', { class: 'wb-section' }, el('h4', { class: 'wb-title', text: title }), children);
}

function workbench(entry, shape, reader) {
  const { verse } = entry;
  const vid = encodeURIComponent(verse.id);
  const post = (path, body) => api(`/verses/${vid}/${path}`, { method: 'POST', body });
  const reload = (message) => reader.reloadVerse(verse.id, message);
  let research = reader.state.research.get(verse.id);
  if (!research) {
    research = { matches: new Map(), open: reader.state.openAuthors === verse.id };
    reader.state.research.set(verse.id, research);
  }

  const details = el('details', { class: 'workbench', open: reader.state.workbench, dataset: { anchor: 'workbench' } });
  details.addEventListener('toggle', () => { reader.state.workbench = details.open; });

  // Verse details
  const verseForm = inlineForm('Edit verse details', () => [
    el('div', { class: 'field-row' },
      field('Language', el('input', { type: 'text', name: 'language', value: verse.language || '', placeholder: 'ur, hi, pa…' })),
      field('Completeness', selectOf('completeness', [['complete', 'Complete'], ['partial', 'Partial (some lines sung)']], verse.completeness || 'complete'))),
    field('Poem (work) title', el('input', { type: 'text', name: 'work_title', value: verse.work?.title || '', placeholder: 'Leave as is to keep the poem' })),
    el('div', { class: 'field-row' },
      field('Position', el('input', { type: 'number', name: 'position', min: '1', value: verse.position ?? '' })),
      field('Role', el('input', { type: 'text', name: 'role', value: verse.role || '', placeholder: 'matla, maqta, body…' }))),
  ], (data) => {
    const patch = {};
    const language = fd(data, 'language').trim();
    if (language && language !== verse.language) patch.language = language;
    const completeness = fd(data, 'completeness');
    if (completeness && completeness !== verse.completeness) patch.completeness = completeness;
    const workTitle = fd(data, 'work_title').trim();
    if (workTitle && workTitle !== (verse.work?.title || '')) patch.work_title = workTitle;
    const position = Number(fd(data, 'position'));
    if (fd(data, 'position') && Number.isInteger(position) && position > 0 && position !== verse.position) patch.position = position;
    const role = fd(data, 'role').trim();
    if (role && role !== verse.role) patch.role = role;
    if (!Object.keys(patch).length) throw new Error('Nothing has changed yet.');
    return api(`/verses/${vid}`, { method: 'PATCH', body: patch });
  }, () => reload('Verse details saved.'), 'Save details');

  // Partial → completion
  const completion = shape.partial || verse.completeness === 'partial'
    ? inlineForm(shape.completes ? 'Edit the published completion' : 'Complete this partial verse', () => [
      el('p', { class: 'field-help', text: 'Write the whole couplet as published. Sung lines keep their ink; the rest shows beneath them in muted italic.' }),
      scriptFields(shape.full),
      el('div', { class: 'field-row' },
        field('Source title', el('input', { type: 'text', name: 'source_title', placeholder: 'e.g. Kulliyat, Rekhta' })),
        field('Source URL', el('input', { type: 'url', name: 'source_url', placeholder: 'https://…' }))),
      field('Kind', selectOf('kind', [['published', 'As published'], ['editorial', 'Editorial']], 'published')),
    ], (data) => {
      const lines = linesFromForm(data);
      if (!lines.roman_lines.length && !lines.urdu_lines.length && !lines.hindi_lines.length) throw new Error('Write the full verse in at least one script.');
      return post('complete', compact({ ...lines, kind: fd(data, 'kind'), source_title: fd(data, 'source_title'), source_url: fd(data, 'source_url') }));
    }, () => reload('Completion saved.'), 'Save completion')
    : null;
  if (completion && !shape.completes) completion.classList.add('attention');

  // Interpretations
  const interpretations = (verse.interpretations || []).slice();
  const interpretationList = interpretations.length ? el('ul', { class: 'wb-list' }, interpretations.map((it) => {
    const del = el('button', {
      type: 'button', class: 'btn ghost small', text: 'Delete',
      onclick: async () => {
        if (!window.confirm('Delete this note for good?')) return;
        del.disabled = true;
        try {
          await api(`/interpretations/${encodeURIComponent(it.id)}`, { method: 'DELETE' });
          await reload('Deleted.');
        } catch (err) { del.disabled = false; toast(err.message, { error: true }); }
      },
    });
    const edit = inlineForm('Edit', () => [
      el('div', { class: 'field-row' },
        field('Kind', selectOf('kind', KIND_OPTIONS, normKind(it.kind) === 'other' ? it.kind : normKind(it.kind))),
        field('Author', el('input', { type: 'text', name: 'author', value: it.author || '' }))),
      field('Text', el('textarea', { name: 'body', rows: '3', value: it.body || '' })),
    ], (data) => {
      const patch = {};
      const body = fd(data, 'body').trim();
      if (!body) throw new Error('The text cannot be empty.');
      if (body !== it.body) patch.body = body;
      if (fd(data, 'kind') !== it.kind) patch.kind = fd(data, 'kind');
      if (fd(data, 'author').trim() !== (it.author || '')) patch.author = fd(data, 'author').trim() || null;
      if (!Object.keys(patch).length) throw new Error('Nothing has changed yet.');
      return api(`/interpretations/${encodeURIComponent(it.id)}`, { method: 'PATCH', body: patch });
    }, () => reload('Saved.'), 'Save');
    return el('li', { class: 'wb-item' },
      el('div', { class: 'wb-item-head' },
        el('span', { class: 'wb-kind', text: KIND_LABEL[it.kind] || titleCase(it.kind) }),
        it.author ? el('span', { class: 'muted', text: `— ${it.author}` }) : null,
        el('span', { class: 'spacer' }), del),
      el('p', { class: 'wb-body', text: it.body }),
      edit);
  })) : el('p', { class: 'empty-line', text: 'No meanings or notes yet.' });

  const addInterpretation = inlineForm('+ Add meaning, sharah or note', () => [
    el('div', { class: 'field-row' },
      field('Kind', selectOf('kind', KIND_OPTIONS, 'literal')),
      field('Author', el('input', { type: 'text', name: 'author', placeholder: 'optional — whose reading' }))),
    field('Text', el('textarea', { name: 'body', required: true, rows: '3' }), { required: true }),
  ], (data) => post('interpretations', compact({ kind: fd(data, 'kind'), body: fd(data, 'body'), author: fd(data, 'author') })),
  () => reload('Kept.'));

  // Motifs
  const motifInput = el('input', { type: 'text', placeholder: 'Add a motif — e.g. fana', 'aria-label': 'New motif', list: 'motif-names' });
  const motifForm = el('form', { class: 'motif-form' }, motifInput, el('button', { type: 'submit', class: 'btn small', text: 'Add' }), motifDatalist());
  motifForm.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const label = motifInput.value.trim().replace(/^#/, '');
    if (!label) return;
    try {
      await post('motifs', { label });
      cache.motifs = null;
      await reload('Motif added.');
    } catch (err) { toast(err.message, { error: true }); }
  });
  const motifChips = el('div', { class: 'motif-picks' }, (verse.motifs || []).map((m) => el('button', {
    type: 'button', class: 'chip', title: 'Remove this motif', 'aria-label': `Remove motif ${motifLabel(m)}`,
    onclick: async (ev) => {
      ev.currentTarget.disabled = true;
      try {
        await api(`/verses/${vid}/motifs/${encodeURIComponent(motifSlug(m))}`, { method: 'DELETE' });
        cache.motifs = null;
        await reload('Motif removed.');
      } catch (err) { toast(err.message, { error: true }); }
    },
  }, `#${motifLabel(m)} ×`)));

  // Readings
  const readings = verse.readings || [];
  const readingsList = el('ul', { class: 'wb-list' }, readings.map((r) => el('li', { class: 'wb-item' },
    el('div', { class: 'wb-item-head' },
      el('span', { class: 'wb-kind', text: readingLabel(r, readings) }),
      r.id === verse.preferred_reading_id ? tagBadge('preferred', 'accepted') : null,
      el('span', { class: 'muted', text: `${lineTotal(r)} ${lineTotal(r) === 1 ? 'line' : 'lines'}` })),
    r.source_label ? el('p', { class: 'wb-body muted', text: r.source_label }) : null)));
  const addReading = inlineForm('+ Add variant reading', () => [
    el('div', { class: 'field-row' },
      field('Kind', selectOf('kind', [['performed', 'As sung (performed)'], ['published', 'As published'], ['remembered', 'As remembered']], 'performed')),
      field('Source label', el('input', { type: 'text', name: 'source_label', placeholder: 'e.g. Abida Parveen, 1994 live' }))),
    scriptFields(),
    el('label', { class: 'check' }, el('input', { type: 'checkbox', name: 'make_preferred' }), 'Make this the preferred reading'),
  ], (data) => {
    const lines = linesFromForm(data);
    if (!lines.roman_lines.length && !lines.urdu_lines.length && !lines.hindi_lines.length) throw new Error('Write the reading in Devanagari, Roman or Urdu script first.');
    return post('readings', compact({ kind: fd(data, 'kind'), source_label: fd(data, 'source_label'), ...lines, make_preferred: data.get('make_preferred') === 'on' }));
  }, () => reload('Reading added.'));

  // Recordings
  const recs = verse.recordings || [];
  const recList = recs.length ? el('ul', { class: 'wb-list' }, recs.map((r) => {
    const ext = timestampedUrl(r);
    return el('li', { class: 'wb-item' },
      el('div', { class: 'wb-item-head' },
        r.recording_id ? el('a', { href: `#/recording/${encodeURIComponent(r.recording_id)}?occ=${encodeURIComponent(r.occurrence_id || '')}` }, `▶ ${r.performer || 'Recording'}`) : el('span', { text: r.performer || 'Recording' }),
        r.timestamp_label ? el('span', { class: 'mono', text: r.timestamp_label }) : null,
        r.role && r.role !== 'base' ? tagBadge(titleCase(r.role)) : null,
        el('span', { class: 'spacer' }),
        ext ? el('a', { class: 'small-link', href: ext, target: '_blank', rel: 'noopener noreferrer' }, 'Open ↗') : null),
      r.title ? el('p', { class: 'wb-body muted', text: r.title }) : null);
  })) : el('p', { class: 'empty-line', text: 'No recordings saved yet.' });
  const addRecording = inlineForm('+ Add recording', () => [
    el('div', { class: 'field-row' },
      field('Performer', el('input', { type: 'text', name: 'performer', required: true, placeholder: 'e.g. Nusrat Fateh Ali Khan' }), { required: true }),
      field('Title', el('input', { type: 'text', name: 'title', placeholder: 'optional' }))),
    field('URL', el('input', { type: 'url', name: 'url', required: true, placeholder: 'https://youtube.com/watch?v=…' }), { required: true }),
    el('div', { class: 'field-row' },
      field('Timestamp', el('input', { type: 'text', name: 'timestamp', placeholder: '14:20 or 14m20s' })),
      field('Role', selectOf('role', [['base', 'base'], ['girah', 'Girah (inserted verse)'], ['repetition', 'Refrain / repetition'], ['improv', 'Improvised']], 'base'))),
    field('Note', el('input', { type: 'text', name: 'note', placeholder: 'optional — e.g. repeated thrice, sargam before' })),
  ], (data) => {
    const ts = fd(data, 'timestamp');
    if (ts && parseTimestamp(ts) === null) throw new Error('Timestamp should look like 14:20, 1:02:03 or 14m20s.');
    return post('recordings', compact({ performer: fd(data, 'performer'), title: fd(data, 'title'), url: fd(data, 'url'), timestamp: ts, role: fd(data, 'role'), note: fd(data, 'note') }));
  }, () => reload('Recording saved.'));

  // Attribution
  const claims = (verse.claims || []).slice().sort((a, b) => (STATUS_RANK[a.status] ?? 9) - (STATUS_RANK[b.status] ?? 9));
  const claimList = claims.length ? el('ul', { class: 'claim-list' }, claims.map((c) => el('li', { class: 'claim' },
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
    })))) : el('p', { class: 'empty-line', text: 'No attribution recorded yet.' });
  const addClaim = inlineForm('+ Add attribution claim', () => [
    el('div', { class: 'field-row' },
      field('Poet / person', el('input', { type: 'text', name: 'person_name', required: true, list: 'poet-names' }), { required: true }),
      field('Status', selectOf('status', [['accepted', 'accepted'], ['supported', 'supported'], ['traditional', 'traditional'], ['suggested', 'suggested'], ['disputed', 'disputed']], 'suggested'))),
    field('Rationale', el('textarea', { name: 'rationale', rows: '2', placeholder: 'e.g. pen name in the closing couplet, or a published source' })),
    el('div', { class: 'field-row' },
      field('Source title', el('input', { type: 'text', name: 'source_title', placeholder: 'e.g. Kulliyat, Rekhta' })),
      field('Source URL', el('input', { type: 'url', name: 'source_url', placeholder: 'https://…' }))),
    field('Stance', selectOf('stance', [['supporting', 'Supporting'], ['contradicting', 'Contradicting']], 'supporting')),
    poetDatalist(),
  ], (data) => post('claims', compact({
    person_name: fd(data, 'person_name'), status: fd(data, 'status'), rationale: fd(data, 'rationale'),
    source_title: fd(data, 'source_title'), source_url: fd(data, 'source_url'), stance: fd(data, 'stance'),
  })), () => { cache.poets = null; return reload('Claim recorded.'); });

  append(details, [
    el('summary', {}, 'Workbench', el('span', { class: 'hint', text: 'edit · complete · attribute' })),
    wbSection('This verse', verseForm, completion),
    wbSection('Meanings & notes', interpretationList, addInterpretation),
    wbSection('Motifs', motifChips, motifForm),
    wbSection('Readings', readingsList, addReading),
    wbSection('Recordings', recList, addRecording),
    wbSection('Attribution & evidence', claimList, addClaim, authorFinder(verse, post, reload, research)),
  ]);
  return details;
}

function motifDatalist() {
  const list = el('datalist', { id: 'motif-names' });
  loadMotifs().then((ms) => ms.forEach((m) => list.append(el('option', { value: m.label || m.slug })))).catch(() => {});
  return list;
}

function occurrenceBadges(occ, verse, shape) {
  const out = [];
  if (occ.role === 'girah') out.push(tagBadge('Girah', 'role-girah', 'A verse from another poem woven into this one'));
  if (occ.role === 'repetition') out.push(tagBadge('Refrain', 'role-refrain', 'Sung again as a refrain'));
  if (occ.role === 'improv') out.push(tagBadge('Improvised', 'role-improv', 'Improvised around the text'));
  if (occ.callback_work_id) out.push(tagBadge('Callback', 'role-callback', `Returns to ${occ.callback_work_title || 'an earlier poem'}`));
  if (!shape.partial && occ.reading_kind === 'performed' && occ.reading_id !== verse.preferred_reading_id) {
    out.push(tagBadge('Variant', 'role-variant', 'Sung with words that differ from the published text'));
  }
  if (shape.partial) out.push(partialBadge(shape));
  return out;
}

/* ========================================================================
   View · Today
   ======================================================================== */

async function renderToday(main, ctx, preloaded = null) {
  const { isCurrent } = ctx;
  const data = preloaded || await api('/today');
  if (!isCurrent()) return;
  const verse = data?.verse;
  if (!verse) {
    setChildren(main, el('div', { class: 'page narrow' },
      el('p', { class: 'quiet-state', text: 'Your Bayāz is still empty — the first page is waiting.' }),
      el('p', { class: 'center' }, el('a', { class: 'btn primary', href: '#/capture', text: 'Capture your first verse' }))));
    return;
  }

  const another = async () => {
    const next = await api('/today/next', { method: 'POST' });
    if (!isCurrent()) return;
    runCleanups();
    await renderToday(main, ctx, next);
    window.scrollTo({ top: 0, behavior: reduceMotion() ? 'auto' : 'smooth' });
  };
  const banner = todayBanner(data, verse, another);
  const opts = { banner, todayId: verse.id, selectVerse: verse.id, explicit: true, sync: false };

  if (data.work_id) {
    const work = await api(`/works/${encodeURIComponent(data.work_id)}`);
    if (!isCurrent()) return;
    if ((work.verses || []).some((v) => v.id === verse.id)) { mountWork(main, work, opts); return; }
  }
  if (data.recording_id) {
    const rec = await api(`/recordings/${encodeURIComponent(data.recording_id)}`);
    if (!isCurrent()) return;
    if ((rec.occurrences || []).some((o) => o.verse_id === verse.id)) {
      mountMehfil(main, rec, { ...opts, selectOcc: data.occurrence_id });
      return;
    }
  }
  mountStandalone(main, verse, opts);
}

function todayBanner(data, verse, onNext) {
  const dateText = fmtDate(data?.date || new Date().toISOString(), { weekday: 'long', day: 'numeric', month: 'long' });
  const btn = el('button', {
    type: 'button', class: 'btn ghost small', text: 'Another page',
    onclick: async () => {
      btn.disabled = true;
      try { await onNext(); } catch (err) { toast(err.message, { error: true }); btn.disabled = false; }
    },
  });
  return el('div', { class: 'today-banner', role: 'note' },
    el('span', { class: 'today-date', text: dateText }),
    el('span', { class: 'sep', 'aria-hidden': 'true', text: '·' }),
    el('span', { class: 'today-reason', text: reasonText(data?.reason, verse) }),
    el('span', { class: 'spacer' }),
    btn);
}

/* ========================================================================
   View · Poem (work) page
   ======================================================================== */

async function renderWork(main, { arg, params, isCurrent }) {
  if (!arg) { go('#/library'); return; }
  const work = await api(`/works/${encodeURIComponent(arg)}`);
  if (!isCurrent()) return;
  const verseId = params.get('verse');
  mountWork(main, work, {
    selectVerse: verseId, explicit: Boolean(verseId), lexeme: params.get('word'),
    openAuthors: params.has('authors') ? verseId : null,
  });
}

function capsuleLine(p) {
  return [p?.lifespan, p?.place, p?.tradition].filter(Boolean).join(' · ');
}

function poetLink(p) {
  if (!p?.name) return el('span', { class: 'muted', text: 'Poet unknown' });
  return p.id ? el('a', { href: `#/poet/${encodeURIComponent(p.id)}`, text: p.name }) : el('span', { text: p.name });
}

function mountWork(main, work, { selectVerse = null, explicit = false, banner = null, todayId = null, sync = true, lexeme = null, openAuthors = null } = {}) {
  const verses = (work.verses || []).slice().sort((a, b) => (a.position ?? 1e9) - (b.position ?? 1e9));
  const entries = verses.map((v, i) => ({ key: v.id, verse: v, number: v.position ?? i + 1, today: v.id === todayId }));
  const reader = createReader({
    entries,
    buildRow: poemRow,
    hashFor: sync ? (e) => `#/work/${encodeURIComponent(work.id)}?verse=${encodeURIComponent(e.key)}` : null,
    jumpFor: (e) => recordingJump(e.verse),
    extras: { workId: work.id },
    openAuthors,
  });

  const spine = el('div', { class: 'spine poem-spine' }, entries.map((e) => reader.row(e)));
  if (!entries.length) spine.append(el('p', { class: 'quiet-state', text: 'No verses in this poem yet.' }));
  reader.bindSpine(spine);

  setChildren(main, readerLayout(reader, banner, workHead(work), spine));
  if (entries.length) startReader(reader, selectVerse, { explicit, lexeme });
}

function workHead(work) {
  const meta = [
    work.radif ? ['Refrain (radif)', work.radif] : null,
    work.qafiya_family ? ['Rhyme (qafiya)', work.qafiya_family] : null,
    work.behr ? ['Metre (behr)', work.behr] : null,
  ].filter(Boolean);
  const source = safeUrl(work.source_url);
  const recs = Array.isArray(work.recordings) ? work.recordings : [];
  const poet = work.poet;
  return el('header', { class: 'work-head' },
    el('p', { class: 'eyebrow', text: [titleCase(work.form || 'poem'), langName(work.language), `${work.verse_count ?? (work.verses || []).length} verses`].filter(Boolean).join(' · ') }),
    el('h1', { class: 'work-title', text: work.title || 'Untitled poem' }),
    el('p', { class: 'work-poet' }, poetLink(poet),
      poet?.takhallus && poet.takhallus !== poet.name ? el('span', { class: 'muted', text: ` · pen name “${poet.takhallus}”` }) : null,
      capsuleLine(poet) ? el('span', { class: 'capsule-line', text: capsuleLine(poet) }) : null),
    meta.length ? el('dl', { class: 'work-meta' }, meta.map(([k, v]) => el('div', {}, el('dt', { text: k }), el('dd', { text: v })))) : null,
    work.story || source ? el('section', { class: 'story-box', 'aria-label': 'Context and story' },
      el('h2', { class: 'story-title', text: 'Context & story' }),
      work.story ? el('p', { class: 'prose', text: work.story }) : null,
      source ? el('a', { class: 'small-link', href: source, target: '_blank', rel: 'noopener noreferrer' }, 'Source ↗') : null) : null,
    recs.length ? el('div', { class: 'hear-pills', role: 'list', 'aria-label': 'Recordings of this poem' }, recs.map((r) => el('a', {
      role: 'listitem', class: 'hear-pill', href: `#/recording/${encodeURIComponent(r.recording_id)}`,
      title: r.title || null,
    }, '▶ Hear in ', el('strong', { text: r.performer ? `${r.performer}’s` : 'a' }), ' mehfil',
    r.first_timestamp_label ? el('span', { class: 'mono', text: ` · ${r.first_timestamp_label}` }) : null))) : null);
}

/** A play control for the first timed recording of a verse (outside a mehfil page). */
function recordingJump(verse) {
  const r = (verse.recordings || []).find((x) => x.recording_id && Number.isFinite(x.start_ms));
  if (!r) return null;
  return el('a', {
    class: 'btn jump', title: `Hear it in ${r.performer || 'the recording'}`,
    href: `#/recording/${encodeURIComponent(r.recording_id)}?occ=${encodeURIComponent(r.occurrence_id || '')}`,
  }, `▶ ${r.timestamp_label || 'Play'}`);
}

function poemRow(entry) {
  const { verse } = entry;
  const shape = quoteShape(verse);
  const rec = (verse.recordings || []).find((x) => x.recording_id && Number.isFinite(x.start_ms));
  const tags = [
    entry.today ? tagBadge('★ Today’s verse', 'today') : null,
    roleBadge(verse.role),
    partialBadge(shape),
    rec ? el('a', {
      class: 'ts-chip', href: `#/recording/${encodeURIComponent(rec.recording_id)}?occ=${encodeURIComponent(rec.occurrence_id || '')}`,
      title: `Hear it · ${rec.performer || 'recording'}`,
    }, `▶ ${rec.timestamp_label}`) : null,
  ].filter(Boolean);
  return el('article', { class: `verse-row${shape.partial ? ' is-partial' : ''}${entry.today ? ' is-today' : ''}`, 'aria-label': `Verse ${entry.number}` },
    el('div', { class: 'row-gutter', 'aria-hidden': 'true' }, el('span', { class: 'num', text: String(entry.number).padStart(2, '0') })),
    el('div', { class: 'row-body' },
      tags.length ? el('div', { class: 'row-tags' }, tags) : null,
      coupletView(verse, { shape, interactive: true })));
}

/* ========================================================================
   View · Mehfil (recording) page
   ======================================================================== */

async function renderRecording(main, { arg, params, isCurrent }) {
  if (!arg) { go('#/library?shelf=mehfils'); return; }
  const rec = await api(`/recordings/${encodeURIComponent(arg)}`);
  if (!isCurrent()) return;
  const occ = params.get('occ');
  const verseId = params.get('verse');
  mountMehfil(main, rec, {
    selectOcc: occ, selectVerse: verseId, explicit: Boolean(occ || verseId), lexeme: params.get('word'),
    openAuthors: params.has('authors') ? verseId : null,
  });
}

const VOICE_COUNT = 6;

function mountMehfil(main, rec, { selectOcc = null, selectVerse = null, explicit = false, banner = null, todayId = null, sync = true, lexeme = null, openAuthors = null } = {}) {
  const occs = (rec.occurrences || []).slice().sort((a, b) => (a.seq ?? 0) - (b.seq ?? 0));
  const voices = rec.voices?.poets || [];
  const voiceIdx = new Map(voices.map((p, i) => [p.id, i]));
  const voiceKey = (occ) => occ.verse?.poet?.id || 'none';
  const vclass = (occ) => (voiceIdx.has(voiceKey(occ)) ? `v${voiceIdx.get(voiceKey(occ)) % VOICE_COUNT}` : 'vnone');
  const view = { mode: 'all', voice: null };
  const entries = occs.map((o) => ({ key: o.occurrence_id, verse: o.verse, occ: o, today: Boolean(todayId) && o.verse_id === todayId }));

  const player = mehfilPlayer(rec, occs, vclass, (o) => reader.select(o.occurrence_id, { scroll: true, sheet: !isSheetLayout() }));

  const occRow = (entry) => {
    const { occ, verse } = entry;
    const shape = quoteShape(verse, occ);
    const poet = verse.poet;
    const cls = ['occ', vclass(occ)];
    if (occ.role === 'girah') cls.push('girah');
    if (occ.callback_work_id) cls.push('callback');
    if (shape.partial) cls.push('is-partial');
    if (view.voice && voiceKey(occ) !== view.voice) cls.push('dim');
    const hidden = view.mode !== 'all' && verse.work?.id !== view.mode;
    return el('article', { class: cls.join(' '), hidden, 'aria-label': `${occ.timestamp_label || ''} — ${poet?.name || 'Unattributed'}` },
      el('div', { class: 'occ-meta' },
        Number.isFinite(occ.start_ms) ? el('button', {
          type: 'button', class: 'ts-btn', title: 'Listen from here',
          onclick: () => { reader.select(entry.key, { sheet: false }); player.play(occ); },
        }, `▶ ${occ.timestamp_label}`) : null,
        poet?.id
          ? el('a', { class: 'voice', href: `#/poet/${encodeURIComponent(poet.id)}` }, el('span', { class: 'dot', 'aria-hidden': 'true' }), poet.name)
          : el('span', { class: 'voice muted' }, el('span', { class: 'dot', 'aria-hidden': 'true' }), 'Unattributed'),
        langBadge(verse.language),
        occurrenceBadges(occ, verse, shape),
        roleBadge(verse.role)),
      coupletView(verse, { occ, shape, interactive: true }),
      occ.callback_work_id ? el('a', { class: 'callback-link', href: `#/work/${encodeURIComponent(occ.callback_work_id)}` }, `Callback → ${occ.callback_work_title || 'the opening poem'}`) : null,
      occ.bayaan ? el('button', {
        type: 'button', class: 'bayaan-chip', title: 'Read what the qawwal said here',
        onclick: () => reader.select(entry.key, { anchor: 'bayaan' }),
      }, `🎙 Qawwal’s bayaan${occ.bayaan_label ? ` · ${occ.bayaan_label}` : ''}`) : null);
  };

  const reader = createReader({
    entries,
    buildRow: occRow,
    hashFor: sync ? (e) => `#/recording/${encodeURIComponent(rec.id)}?occ=${encodeURIComponent(e.key)}` : null,
    jumpFor: (e) => (Number.isFinite(e.occ.start_ms) ? el('button', {
      type: 'button', class: 'btn jump', title: 'Play this verse in the recording',
      onclick: () => { if (isSheetLayout()) reader.close(); player.play(e.occ); },
    }, `▶ Jump ${e.occ.timestamp_label}`) : null),
    onSelect: (e) => player.setCurrent(e.occ),
    extras: { recordingId: rec.id, performer: rec.performer, playAt: (ms, e) => player.play(e.occ, ms) },
    openAuthors,
  });

  // Spine grouped by movement, with a time range per group.
  const endOf = (i) => occs[i].end_ms ?? occs.slice(i + 1).find((o) => Number.isFinite(o.start_ms))?.start_ms ?? rec.duration_ms ?? null;
  const groups = [];
  occs.forEach((o, i) => {
    const mv = o.movement || '';
    if (!groups.length || groups.at(-1).movement !== mv) groups.push({ movement: mv, items: [] });
    groups.at(-1).items.push({ entry: entries[i], end: endOf(i) });
  });
  const spine = el('div', { class: 'spine mehfil-spine' });
  const groupNodes = groups.map((g) => {
    const first = g.items[0].entry.occ;
    const last = g.items.at(-1).end;
    const range = Number.isFinite(first.start_ms)
      ? `${first.timestamp_label}${Number.isFinite(last) ? `–${fmtSeconds(last / 1000)}` : ''}` : '';
    const node = el('section', { class: 'movement', 'aria-label': g.movement || 'Passage' },
      g.movement ? el('h2', { class: 'movement-head' }, el('span', { class: 'movement-name', text: g.movement }), range ? el('span', { class: 'mono range', text: range }) : null) : null,
      g.items.map(({ entry }) => reader.row(entry)));
    spine.append(node);
    return { node, keys: g.items.map(({ entry }) => entry.key) };
  });
  if (!occs.length) spine.append(el('p', { class: 'quiet-state', text: 'No verses have been timed in this recording yet.' }));
  reader.bindSpine(spine);

  // Mode switch: the whole mehfil as sung, or one anchor poem's verses.
  const anchors = rec.anchor_works || [];
  const anchorLink = el('p', { class: 'anchor-link', hidden: true });
  const modeSeg = anchors.length ? el('div', { class: 'segmented mode-switch', role: 'group', 'aria-label': 'View' },
    el('button', { type: 'button', 'aria-pressed': 'true', dataset: { mode: 'all' }, onclick: () => setMode('all') }, 'As sung · full mehfil'),
    anchors.map((a) => el('button', { type: 'button', 'aria-pressed': 'false', dataset: { mode: a.id }, title: a.poet?.name ? `${a.title} · ${a.poet.name}` : a.title, onclick: () => setMode(a.id) }, a.title))) : null;

  const setMode = (mode) => {
    view.mode = mode;
    modeSeg?.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)));
    const visible = [];
    for (const e of entries) {
      const show = mode === 'all' || e.verse.work?.id === mode;
      const node = reader.rows.get(e.key);
      if (node) node.hidden = !show;
      if (show) visible.push(e.key);
    }
    groupNodes.forEach((g) => { g.node.hidden = !g.keys.some((k) => visible.includes(k)); });
    const anchor = anchors.find((a) => a.id === mode);
    anchorLink.hidden = !anchor;
    if (anchor) setChildren(anchorLink, el('a', { href: `#/work/${encodeURIComponent(anchor.id)}` }, `Read “${anchor.title}” as a whole poem →`));
    else setChildren(anchorLink);
    reader.setOrder(visible);
  };

  // Voice filter: dim rows that are not this poet's.
  const voiceLink = el('a', { class: 'small-link', hidden: true });
  const pill = (key, name, count, cls) => el('button', {
    type: 'button', class: `voice-pill ${cls}`, 'aria-pressed': 'false', dataset: { voice: key },
    onclick: () => setVoice(view.voice === key ? null : key),
  }, el('span', { class: 'dot', 'aria-hidden': 'true' }), name, count ? el('span', { class: 'count', text: String(count) }) : null);
  const voicePills = voices.length ? el('div', { class: 'voice-pills', role: 'group', 'aria-label': 'Filter by voice' },
    voices.map((p, i) => pill(p.id, p.name, p.occurrence_count, `v${i % VOICE_COUNT}`)),
    rec.voices?.unattributed_count ? pill('none', 'Unattributed', rec.voices.unattributed_count, 'vnone') : null,
    voiceLink) : null;

  const setVoice = (key) => {
    view.voice = key;
    voicePills?.querySelectorAll('.voice-pill').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.voice === key)));
    for (const e of entries) reader.rows.get(e.key)?.classList.toggle('dim', Boolean(key) && voiceKey(e.occ) !== key);
    const p = voices.find((x) => x.id === key);
    voiceLink.hidden = !p;
    if (p) { voiceLink.href = `#/poet/${encodeURIComponent(p.id)}`; voiceLink.textContent = `Open attribution · ${p.name} →`; }
  };

  const langs = (rec.voices?.languages || []).map((l) => langName(l.language)).join(' · ');
  const head = el('header', { class: 'work-head mehfil-head' },
    el('p', { class: 'eyebrow', text: ['Mehfil', fmtWhen(rec.date), rec.venue].filter(Boolean).join(' · ') }),
    el('h1', { class: 'work-title', text: rec.performance_title || rec.title || 'Untitled recording' }),
    el('p', { class: 'work-poet' },
      rec.performer_id ? el('a', { href: `#/poet/${encodeURIComponent(rec.performer_id)}`, text: rec.performer || 'Performer' }) : el('span', { text: rec.performer || 'Unknown performer' }),
      el('span', { class: 'capsule-line', text: [rec.duration_label, `${rec.occurrence_count ?? occs.length} verses sung`, langs].filter(Boolean).join(' · ') })),
    rec.performance_title && rec.title && rec.title !== rec.performance_title ? el('p', { class: 'muted small', text: rec.title }) : null,
    rec.notes ? el('p', { class: 'mehfil-notes', text: rec.notes }) : null,
    modeSeg ? el('div', { class: 'mehfil-controls' }, modeSeg, anchorLink) : null,
    voicePills);

  setChildren(main, readerLayout(reader, banner, head, spine), player.bar);
  player.mount();

  let key = selectOcc && reader.entry(selectOcc) ? selectOcc : null;
  if (!key && selectVerse) key = entries.find((e) => e.verse?.id === selectVerse)?.key || null;
  if (entries.length) startReader(reader, key, { explicit: explicit && Boolean(key), lexeme });
}

/**
 * Docked listen bar: play button, current verse, a proportional timeline coloured by voice,
 * and a compact youtube-nocookie player created only when the reader presses play.
 */
function mehfilPlayer(rec, occs, vclass, onPick) {
  const timed = occs.filter((o) => Number.isFinite(o.start_ms));
  const duration = rec.duration_ms || Math.max(1, ...timed.map((o) => o.end_ms || o.start_ms || 0));
  const youtubeId = rec.provider === 'youtube' && rec.external_id ? String(rec.external_id) : null;
  const YT_ORIGIN = 'https://www.youtube-nocookie.com';
  let current = null;
  let playingOcc = null;
  let frame = null;
  let showVideo = true;
  let paused = false;
  let ready = false;
  let pendingCmd = null;

  function postYT(payload) {
    try {
      frame?.contentWindow?.postMessage(JSON.stringify(payload), YT_ORIGIN);
    } catch { /* ignore cross-origin postMessage errors */ }
  }

  function sendYouTube(func) {
    if (!frame) return;
    if (!ready) { pendingCmd = func; return; }
    postYT({ event: 'command', func, args: [] });
  }

  function onYouTubeMessage(ev) {
    if (ev.origin !== YT_ORIGIN || !frame || ev.source !== frame.contentWindow) return;
    let msg;
    try { msg = typeof ev.data === 'string' ? JSON.parse(ev.data) : ev.data; } catch { return; }
    if (!msg || typeof msg !== 'object') return;
    if (msg.event === 'onReady') {
      ready = true;
      postYT({ event: 'command', func: 'addEventListener', args: ['onStateChange'] });
      if (pendingCmd) { const fn = pendingCmd; pendingCmd = null; sendYouTube(fn); }
    }
    const state = msg.event === 'onStateChange' ? msg.info
      : (msg.event === 'infoDelivery' && msg.info && typeof msg.info.playerState === 'number' ? msg.info.playerState : null);
    if (state === 1) { ready = true; paused = false; syncFrame(); }
    else if (state === 2 || state === 0) { ready = true; paused = true; syncFrame(); }
  }

  const tsText = el('span', { class: 'mono', text: '0:00' });
  const playBtn = el('button', { type: 'button', class: 'btn primary play-btn', onclick: () => current && play(current) }, '▶ Listen at ', tsText);
  const pauseBtn = el('button', {
    type: 'button', class: 'btn primary small', hidden: true, text: '⏸ Pause',
    title: 'Pause or resume without losing your place',
    onclick: () => {
      if (!frame) return;
      paused = !paused;
      sendYouTube(paused ? 'pauseVideo' : 'playVideo');
      syncFrame();
    },
  });
  const label = el('span', { class: 'player-label' });
  const videoBtn = el('button', {
    type: 'button', class: 'btn ghost small', 'aria-pressed': 'false', hidden: true, text: '▾ Collapse',
    title: 'Collapse video while keeping audio playing in the background',
    onclick: () => {
      if (!frame) return;
      showVideo = !showVideo;
      syncFrame();
    },
  });
  const stopBtn = el('button', { type: 'button', class: 'btn ghost small', hidden: true, text: '■ Stop', onclick: () => stop() });
  const external = el('a', { class: 'small-link', target: '_blank', rel: 'noopener noreferrer', text: youtubeId ? 'YouTube ↗' : 'Open recording ↗' });
  const frameTitle = el('span', { class: 'player-frame-title', text: 'Now playing' });
  const collapseTopBtn = el('button', {
    type: 'button', class: 'btn ghost small', text: '▾ Collapse (keep playing)',
    title: 'Collapse video and keep listening in the background',
    onclick: () => { showVideo = false; syncFrame(); },
  });
  const frameBar = el('div', { class: 'player-frame-bar' }, frameTitle, collapseTopBtn);
  const frameStage = el('div', { class: 'player-frame-stage' });
  const frameWrap = el('div', { class: 'player-frame', hidden: true }, frameBar, frameStage);
  const timeline = el('div', { class: 'timeline', role: 'group', 'aria-label': 'Performance timeline — jump to a verse' });
  const segs = new Map();
  timed.forEach((o) => {
    const i = occs.indexOf(o);
    const end = o.end_ms ?? occs.slice(i + 1).find((n) => Number.isFinite(n.start_ms))?.start_ms ?? duration;
    const who = o.verse?.poet?.name || 'Unattributed';
    const seg = el('button', {
      type: 'button', class: `seg ${vclass(o)}`, title: `${o.timestamp_label} · ${who}`,
      'aria-label': `Jump to ${o.timestamp_label}, ${who}`,
      onclick: () => { onPick(o); if (frame) play(o); },
    });
    seg.style.left = `${Math.min(100, (o.start_ms / duration) * 100).toFixed(3)}%`;
    seg.style.width = `${Math.max(0.5, ((Math.max(end, o.start_ms) - o.start_ms) / duration) * 100).toFixed(3)}%`;
    segs.set(o.occurrence_id, seg);
    timeline.append(seg);
  });

  const bar = el('div', { class: 'player-bar', role: 'region', 'aria-label': 'Listen to this mehfil' },
    el('div', { class: 'player-inner' },
      frameWrap,
      el('div', { class: 'player-row' }, pauseBtn, playBtn, label, el('span', { class: 'spacer' }), videoBtn, stopBtn, external),
      timeline.childElementCount ? timeline : null));

  function syncFrame() {
    const active = Boolean(frame);
    frameWrap.hidden = !active;
    frameWrap.classList.toggle('collapsed', active && !showVideo);
    bar.classList.toggle('bg-playing', active && !showVideo && !paused);
    pauseBtn.hidden = !active;
    pauseBtn.textContent = paused ? '▶ Resume' : '⏸ Pause';
    playBtn.classList.toggle('primary', !active);
    playBtn.classList.toggle('ghost', active);
    playBtn.classList.toggle('small', active);
    setChildren(playBtn, active ? '↺ ' : '▶ Listen at ', tsText);
    playBtn.title = active ? 'Jump player to the selected verse’s timestamp' : 'Start listening from this verse';
    videoBtn.hidden = !active;
    videoBtn.setAttribute('aria-pressed', String(active && showVideo));
    videoBtn.textContent = showVideo ? '▾ Collapse' : (paused ? '▴ Show video' : '▴ Show video · playing');
    stopBtn.hidden = !active;
    if (playingOcc) {
      frameTitle.textContent = `${paused ? 'Paused' : 'Playing'} · ${playingOcc.verse?.poet?.name || 'Mehfil'} (${playingOcc.timestamp_label || '0:00'})`;
    }
  }

  function setCurrent(o) {
    if (!o) return;
    current = o;
    tsText.textContent = o.timestamp_label || fmtSeconds((o.start_ms || 0) / 1000);
    const first = readingMap(quoteShape(o.verse, o).sung);
    const line = first.roman.find(Boolean) || first.hi.find(Boolean) || first.ur.find(Boolean) || '';
    setChildren(label, el('span', { class: `dot ${vclass(o)}`, 'aria-hidden': 'true' }),
      el('span', { class: 'player-line', text: line }),
      el('span', { class: 'player-who', text: o.verse?.poet?.name || 'Unattributed' }));
    external.href = timestampedUrl({ url: rec.url, start_ms: o.start_ms }) || safeUrl(rec.url) || '#';
    segs.forEach((s, k) => s.classList.toggle('current', k === o.occurrence_id));
  }

  function play(o, ms = o.start_ms) {
    setCurrent(o);
    playingOcc = o;
    paused = false;
    if (o?.verse_id) api(`/verses/${encodeURIComponent(o.verse_id)}/listen`, { method: 'POST' }).catch(() => {});
    const seconds = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
    if (!youtubeId) {
      const href = timestampedUrl({ url: rec.url, start_ms: ms });
      if (href) window.open(href, '_blank', 'noopener,noreferrer');
      return;
    }
    if (!frame) {
      showVideo = true;
      frame = el('iframe', {
        title: `${rec.performance_title || rec.title || 'Recording'} — YouTube player`,
        allow: 'autoplay; encrypted-media; picture-in-picture; fullscreen',
        referrerpolicy: 'strict-origin-when-cross-origin',
      });
      frame.addEventListener('load', () => {
        postYT({ event: 'listening', id: 1 });
        postYT({ event: 'command', func: 'addEventListener', args: ['onStateChange'] });
      });
      frameStage.append(frame);
    }
    ready = false;
    pendingCmd = null;
    const origin = encodeURIComponent(location.origin);
    frame.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(youtubeId)}?start=${seconds}&autoplay=1&rel=0&playsinline=1&enablejsapi=1&origin=${origin}`;
    syncFrame();
  }

  function stop() {
    frame?.remove();
    frame = null;
    playingOcc = null;
    paused = false;
    ready = false;
    pendingCmd = null;
    showVideo = true;
    syncFrame();
  }

  function mount() {
    document.body.classList.add('has-player');
    window.addEventListener('message', onYouTubeMessage);
    const root = document.documentElement;
    const measure = () => root.style.setProperty('--dock', `${Math.ceil(bar.getBoundingClientRect().height)}px`);
    measure();
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(measure) : null;
    ro?.observe(bar);
    onLeave(() => {
      window.removeEventListener('message', onYouTubeMessage);
      ro?.disconnect();
      stop();
      root.style.removeProperty('--dock');
      document.body.classList.remove('has-player');
    });
  }

  if (timed[0]) setCurrent(timed[0]);
  else external.href = safeUrl(rec.url) || '#';
  return { bar, play, setCurrent, mount };
}

/* ========================================================================
   View · Verse (routes into its poem or mehfil, else stands alone)
   ======================================================================== */

async function renderVerse(main, { arg, params, isCurrent }) {
  if (!arg) { go('#/library'); return; }
  const verse = await api(`/verses/${encodeURIComponent(arg)}`);
  if (!isCurrent()) return;
  const id = encodeURIComponent(verse.id);
  const authors = params.has('authors') ? '&authors=1' : '';
  if (!params.has('standalone')) {
    if (verse.work?.id) { redirect(`#/work/${encodeURIComponent(verse.work.id)}?verse=${id}${authors}`); return; }
    const recIds = [...new Set((verse.recordings || []).map((r) => r.recording_id).filter(Boolean))];
    if (recIds.length) {
      const list = (await api('/recordings').catch(() => null))?.items || [];
      if (!isCurrent()) return;
      const multi = list.find((r) => recIds.includes(r.id) && Number(r.occurrence_count) > 1);
      if (multi) { redirect(`#/recording/${encodeURIComponent(multi.id)}?verse=${id}${authors}`); return; }
    }
  }
  mountStandalone(main, verse, { explicit: true, openAuthors: params.has('authors') ? verse.id : null, lexeme: params.get('word') });
}

function mountStandalone(main, verse, { banner = null, todayId = null, explicit = false, openAuthors = null, lexeme = null } = {}) {
  const entry = { key: verse.id, verse, number: verse.position ?? 1, today: verse.id === todayId };
  const reader = createReader({ entries: [entry], buildRow: poemRow, jumpFor: (e) => recordingJump(e.verse), openAuthors });
  const spine = el('div', { class: 'spine poem-spine single' }, reader.row(entry));
  reader.bindSpine(spine);
  const poet = verse.poet;
  const head = el('header', { class: 'work-head' },
    el('p', { class: 'eyebrow', text: ['A single verse', langName(verse.language)].filter(Boolean).join(' · ') }),
    el('h1', { class: 'work-title' }, poetLink(poet || (poetOf(verse) ? { name: poetOf(verse) } : null))),
    capsuleLine(poet) ? el('p', { class: 'work-poet' }, el('span', { class: 'capsule-line', text: capsuleLine(poet) })) : null);
  setChildren(main, readerLayout(reader, banner, head, spine));
  startReader(reader, verse.id, { explicit, lexeme });
}

/* ========================================================================
   View · Library (Poems · Mehfils · Verses)
   ======================================================================== */

const SHELVES = [['poems', 'Poems'], ['mehfils', 'Mehfils'], ['verses', 'Verses']];

async function renderLibrary(main, { params, isCurrent }) {
  const state = {
    q: params.get('q') || '',
    motif: params.get('motif') || '',
    poet: params.get('poet') || '',
    shelf: SHELVES.some(([k]) => k === params.get('shelf')) ? params.get('shelf') : 'poems',
  };
  const filtering = () => Boolean(state.q.trim() || state.motif || state.poet);

  const input = el('input', {
    type: 'search', id: 'library-search', value: state.q, autocomplete: 'off', spellcheck: 'false',
    placeholder: 'Search Devanagari, Roman or Urdu — e.g. दीवाने, der haram', 'aria-label': 'Search your Bayāz',
  });
  const shelfSeg = el('div', { class: 'segmented shelf-switch', role: 'group', 'aria-label': 'Shelf' },
    SHELVES.map(([key, label]) => el('button', {
      type: 'button', dataset: { shelf: key }, 'aria-pressed': 'false',
      onclick: () => {
        state.shelf = key;
        if (key !== 'verses') {
          state.q = ''; state.motif = ''; state.poet = '';
          input.value = ''; poetSelect.value = '';
          motifRow.querySelectorAll('.chip').forEach((c) => c.setAttribute('aria-pressed', 'false'));
        }
        refresh();
      },
    }, label)));
  const motifRow = el('div', { class: 'filter-row', role: 'group', 'aria-label': 'Motifs' }, el('span', { class: 'label', text: 'Motifs' }));
  const poetSelect = el('select', { 'aria-label': 'Poet' }, el('option', { value: '', text: 'All poets' }));
  const results = el('div', {}, loading('Gathering the shelves…'));

  setChildren(main, 
    el('header', { class: 'view-head' },
      el('h1', { class: 'view-title', text: 'Library' }),
      el('p', { class: 'view-sub', text: 'Whole poems and whole mehfils first. Search by sound or script, or follow a motif, to find single couplets.' })),
    el('div', { class: 'search-wrap' }, input, el('span', { class: 'kbd', 'aria-hidden': 'true', text: '/' })),
    el('div', { class: 'filters' }, shelfSeg, motifRow, el('div', { class: 'filter-row' }, el('span', { class: 'label', text: 'Poet' }), poetSelect)),
    results);

  const syncHash = () => {
    const p = new URLSearchParams();
    if (state.q) p.set('q', state.q);
    if (state.motif) p.set('motif', state.motif);
    if (state.poet) p.set('poet', state.poet);
    if (!filtering() && state.shelf !== 'poems') p.set('shelf', state.shelf);
    const qs = p.toString();
    history.replaceState(null, '', `#/library${qs ? `?${qs}` : ''}`);
  };

  let reqToken = 0;
  const refresh = async () => {
    const mine = ++reqToken;
    syncHash();
    const shelf = filtering() ? 'verses' : state.shelf;
    shelfSeg.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.shelf === shelf)));
    setChildren(results, loading(state.q ? 'Listening for matches…' : 'Gathering the shelves…'));
    try {
      let content;
      if (filtering() || shelf === 'verses') content = await verseResults(state);
      else if (shelf === 'mehfils') {
        const items = (await api('/recordings'))?.items || [];
        content = items.length
          ? [el('p', { class: 'result-count', text: `${items.length} ${items.length === 1 ? 'recording' : 'recordings'}` }), el('ul', { class: 'shelf-grid' }, items.map(mehfilCard))]
          : [el('p', { class: 'quiet-state', text: 'No recordings yet — collect one from Channels or Capture.' })];
      } else {
        const items = (await api('/works'))?.items || [];
        content = items.length
          ? [el('p', { class: 'result-count', text: `${items.length} ${items.length === 1 ? 'poem' : 'poems'}` }), el('ul', { class: 'shelf-grid' }, items.map(poemCard))]
          : [el('p', { class: 'quiet-state' }, 'No poems yet. ', el('a', { href: '#/capture', text: 'Capture a verse →' }))];
      }
      if (mine !== reqToken || !isCurrent()) return;
      setChildren(results, ...content);
    } catch (err) {
      if (mine === reqToken) setChildren(results, errorState(err, refresh));
    }
  };

  input.addEventListener('input', debounce(() => { state.q = input.value; refresh(); }, 220));
  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter') { ev.preventDefault(); state.q = input.value; refresh(); }
  });
  poetSelect.addEventListener('change', () => { state.poet = poetSelect.value; refresh(); });

  loadMotifs().then((motifs) => {
    if (!isCurrent()) return;
    if (!motifs.length) { motifRow.append(el('span', { class: 'muted mono', text: 'none yet' })); return; }
    motifs.forEach((m) => {
      const slug = m.slug || m.label;
      motifRow.append(el('button', {
        type: 'button', class: 'chip', 'aria-pressed': String(state.motif === slug), dataset: { slug },
        onclick: () => {
          state.motif = state.motif === slug ? '' : slug;
          motifRow.querySelectorAll('.chip').forEach((c) => c.setAttribute('aria-pressed', String(c.dataset.slug === state.motif)));
          refresh();
        },
      }, `#${motifLabel(m)}`, m.verse_count ? el('span', { class: 'count', text: m.verse_count }) : null));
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

async function verseResults(state) {
  let items, countText;
  if (state.q.trim()) {
    const res = await api(`/search?q=${encodeURIComponent(state.q.trim())}`);
    let hits = res?.items || [];
    if (state.motif) hits = hits.filter((h) => summaryHasMotif(h.verse, state.motif));
    if (state.poet) hits = hits.filter((h) => summaryHasPoet(h.verse, state.poet));
    items = hits.map((h) => ({ verse: h.verse, match_kind: h.match_kind, matched_text: h.matched_text }));
    countText = `${items.length} ${items.length === 1 ? 'match' : 'matches'} for “${state.q.trim()}”`;
  } else {
    const p = new URLSearchParams({ limit: '200' });
    if (state.motif) p.set('motif', state.motif);
    if (state.poet) p.set('poet', state.poet);
    const res = await api(`/verses?${p}`);
    items = (res?.items || []).map((v) => ({ verse: v }));
    const total = res?.total ?? items.length;
    countText = `${total} ${total === 1 ? 'verse' : 'verses'}`;
  }
  if (!items.length) {
    return [el('p', { class: 'quiet-state' },
      state.q ? 'Nothing matched — try another spelling, or the Urdu or Devanagari script.' : 'No verses here yet. ',
      state.q ? null : el('a', { href: '#/capture', text: 'Capture one →' }))];
  }
  return [el('p', { class: 'result-count', text: countText }),
    el('ul', { class: 'verse-cards' }, items.map((it) => verseCard(it.verse, it)))];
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

function poemCard(w) {
  const recs = Number(w.recording_count) || 0;
  return el('li', { class: 'shelf-card poem-card' },
    el('a', { href: `#/work/${encodeURIComponent(w.id)}` },
      el('p', { class: 'eyebrow', text: [titleCase(w.form || 'poem'), langName(w.language)].filter(Boolean).join(' · ') }),
      el('h2', { class: 'card-title', text: w.title || 'Untitled poem' }),
      el('p', { class: 'card-poet', text: w.poet?.name || 'Poet unknown' }),
      w.preview ? cardCouplet(w.preview) : null,
      w.story_excerpt ? el('p', { class: 'card-excerpt', text: w.story_excerpt }) : null,
      el('p', { class: 'card-foot' },
        `${w.verse_count ?? 0} ${w.verse_count === 1 ? 'verse' : 'verses'}`,
        recs ? el('span', { class: 'rec-mark', text: ` · ▶ ${recs} ${recs === 1 ? 'recording' : 'recordings'}` }) : null)));
}

function mehfilCard(r) {
  const poets = (r.poets || []).map((p) => p.name).filter(Boolean);
  return el('li', { class: 'shelf-card mehfil-card' },
    el('a', { href: `#/recording/${encodeURIComponent(r.id)}` },
      el('p', { class: 'eyebrow', text: ['Mehfil', fmtWhen(r.date), r.venue].filter(Boolean).join(' · ') }),
      el('h2', { class: 'card-title', text: r.performance_title || r.title || 'Untitled recording' }),
      el('p', { class: 'card-poet', text: r.performer || 'Unknown performer' }),
      poets.length ? el('p', { class: 'card-voices', text: `Voices · ${poets.join(' · ')}` }) : null,
      (r.anchor_works || []).length ? el('p', { class: 'card-excerpt', text: `Anchored in ${(r.anchor_works || []).map((a) => `“${a.title}”`).join(' & ')}` }) : null,
      el('p', { class: 'card-foot', text: [r.duration_label, `${r.occurrence_count ?? 0} ${r.occurrence_count === 1 ? 'verse' : 'verses'} sung`, (r.languages || []).map(langName).join(' · ')].filter(Boolean).join(' · ') })));
}

/* ========================================================================
   View · Poet / person
   ======================================================================== */

async function renderPoet(main, { arg, isCurrent }) {
  if (!arg) { go('#/library'); return; }
  const p = await api(`/people/${encodeURIComponent(arg)}`);
  if (!isCurrent()) return;
  const works = p.works || [];
  const performances = p.performances || [];
  const verses = p.verses || [];
  const others = p.other_claims || [];
  const variants = (p.variants || []).map((v) => (typeof v === 'string' ? v : v?.name || v?.text)).filter(Boolean);

  setChildren(main, 
    el('header', { class: 'view-head poet-head' },
      el('p', { class: 'eyebrow', text: [p.tradition, p.verse_count ? `${p.verse_count} verses` : null].filter(Boolean).join(' · ') || 'Person' }),
      el('h1', { class: 'view-title', text: p.name }),
      el('p', { class: 'capsule-line' },
        p.takhallus && p.takhallus !== p.name ? el('span', {}, 'pen name ', el('em', { text: p.takhallus })) : null,
        p.takhallus && p.takhallus !== p.name && (p.lifespan || p.place) ? ' · ' : null,
        [p.lifespan, p.place].filter(Boolean).join(' · ')),
      p.capsule ? el('p', { class: 'prose poet-bio', text: p.capsule }) : null,
      variants.length ? el('p', { class: 'muted small', text: `Also written ${variants.join(' · ')}` }) : null),
    works.length ? el('section', { class: 'shelf-section' },
      el('h2', { class: 'section-title', text: 'Poems' }),
      el('ul', { class: 'shelf-grid' }, works.map((w) => poemCard({ ...w, poet: { name: p.name } })))) : null,
    performances.length ? el('section', { class: 'shelf-section' },
      el('h2', { class: 'section-title', text: 'Performances' }),
      el('ul', { class: 'shelf-grid' }, performances.map((r) => mehfilCard({ ...r, id: r.recording_id, performer: p.name })))) : null,
    verses.length ? el('section', { class: 'shelf-section' },
      el('h2', { class: 'section-title' }, 'Verses', el('span', { class: 'hint', text: `${verses.length}` })),
      el('ul', { class: 'verse-cards' }, verses.map((v) => verseCard(v)))) : null,
    others.length ? el('section', { class: 'shelf-section' },
      el('h2', { class: 'section-title' }, 'Also credited', el('span', { class: 'hint', text: 'claims under review' })),
      el('ul', { class: 'verse-cards' }, others.map((c) => verseCard(c.verse ? { ...c.verse } : { id: c.verse_id })))) : null,
    !works.length && !performances.length && !verses.length ? el('p', { class: 'quiet-state', text: 'Nothing gathered for this person yet.' }) : null);
}

/* ========================================================================
   View · Word (one lexeme across poets)
   ======================================================================== */

async function renderWord(main, { arg, isCurrent }) {
  if (!arg) { go('#/lughat'); return; }
  const lx = await api(`/lughat/${encodeURIComponent(arg)}`);
  if (!isCurrent()) return;
  const verses = lx.verses || [];
  const aliases = (lx.aliases || []).map((a) => a?.text || a).filter(Boolean);
  const senses = (lx.senses || []).filter((s) => s.gloss || s.notes);
  setChildren(main, 
    el('a', { class: 'back-link', href: '#/lughat', text: '← Glossary' }),
    el('header', { class: 'word-head' },
      el('div', { class: 'word-headwords' },
        lx.headword_hi ? el('span', { class: 'hindi', lang: 'hi', text: lx.headword_hi }) : null,
        lx.headword_roman ? el('span', { class: 'roman', text: lx.headword_roman }) : null,
        lx.headword_ur ? el('span', { class: 'urdu', lang: 'ur', dir: 'rtl', text: lx.headword_ur }) : null),
      el('p', { class: 'eyebrow', text: [lx.origin, lx.verse_count ? `${lx.verse_count} ${lx.verse_count === 1 ? 'verse' : 'verses'}` : null, (lx.poets || []).join(' · ')].filter(Boolean).join(' · ') }),
      lx.gloss ? el('p', { class: 'word-gloss', text: lx.gloss }) : null,
      lx.resonance ? el('p', { class: 'resonance', text: lx.resonance }) : null,
      senses.length > 1 || (senses[0] && senses[0].gloss !== lx.gloss) ? el('ol', { class: 'senses' }, senses.map((s) => el('li', {},
        s.gloss ? el('strong', { text: s.gloss }) : null, s.notes ? el('span', { class: 'muted', text: ` — ${s.notes}` }) : null))) : null,
      aliases.length ? el('p', { class: 'muted small', text: `Also spelled ${aliases.join(' · ')}` }) : null),
    el('section', { class: 'shelf-section' },
      el('h2', { class: 'section-title' }, 'Across poets', el('span', { class: 'hint', text: 'the word is highlighted in each couplet' })),
      verses.length
        ? el('ul', { class: 'verse-cards' }, verses.map((v) => verseCard(v, { spans: v.spans || [] })))
        : el('p', { class: 'empty-line', text: 'Not yet marked in any verse.' })));
}

/* ========================================================================
   View · Glossary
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
      setChildren(list, el('p', { class: 'quiet-state', text: 'Your glossary is empty. Words gather here as you annotate verses.' }));
      return;
    }
    if (!shown.length) { setChildren(list, el('p', { class: 'quiet-state', text: 'No word matches that.' })); return; }
    setChildren(list, 
      el('p', { class: 'result-count', text: `${shown.length} ${shown.length === 1 ? 'word' : 'words'}` }),
      el('ul', { class: 'lughat-list' }, shown.map(lughatEntry)));
  };
  input.addEventListener('input', debounce(draw, 120));

  setChildren(main, 
    el('header', { class: 'view-head' },
      el('h1', { class: 'view-title', text: 'Glossary' }),
      el('p', { class: 'view-sub', text: 'Look up a word, its meaning and the couplets where it appears.' })),
    el('div', { class: 'search-wrap' }, input),
    originRow ? el('div', { class: 'filters' }, originRow) : null,
    list);
  draw();
}

function lughatEntry(lx) {
  const verses = Array.isArray(lx.verses) ? lx.verses : [];
  const href = `#/word/${encodeURIComponent(lx.id)}`;
  let loaded = false;
  const holder = el('div', { class: 'occurrences' }, loading('Opening the couplets…'));
  const details = verses.length ? el('details', {},
    el('summary', { text: `Appears in ${verses.length} ${verses.length === 1 ? 'verse' : 'verses'}` }),
    holder) : null;
  details?.addEventListener('toggle', async () => {
    if (!details.open || loaded) return;
    loaded = true;
    try {
      const full = await api(`/lughat/${encodeURIComponent(lx.id)}`);
      setChildren(holder, el('ul', { class: 'verse-cards compact' }, (full.verses || []).map((v) => verseCard(v, { spans: v.spans || [] }))));
    } catch (err) {
      loaded = false;
      setChildren(holder, errorState(err));
    }
  });
  return el('li', { class: 'lughat-entry' },
    el('div', { class: 'lughat-head' },
      el('a', { class: 'headword-link', href }, headword(lx)),
      lx.origin ? el('span', { class: 'badge', text: lx.origin }) : null),
    lx.gloss ? el('p', { class: 'gloss-line', text: lx.gloss }) : null,
    lx.resonance ? el('p', { class: 'resonance', text: lx.resonance }) : null,
    details,
    el('a', { class: 'small-link', href }, 'Open the word →'));
}

/* ========================================================================
   Find the poet (archive search for attribution evidence)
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
    setChildren(results, ...matches.map((m) => {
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

function poetDatalist() {
  const list = el('datalist', { id: 'poet-names' });
  loadPoets().then((poets) => poets.forEach((p) => list.append(el('option', { value: p.name })))).catch(() => {});
  return list;
}

/* ========================================================================
   View · Channels (saved YouTube channels)
   ======================================================================== */

const youtubeWatchUrl = (v) => safeUrl(v?.url) || (v?.video_id ? `https://www.youtube.com/watch?v=${encodeURIComponent(v.video_id)}` : null);

function captureFromYoutube(url) {
  go(`#/capture?yt=${encodeURIComponent(url)}`);
}

async function renderChannels(main, { arg, isCurrent }) {
  const [res, recs] = await Promise.all([api('/channels'), api('/recordings').catch(() => null)]);
  if (!isCurrent()) return;
  // "Stored · N" links straight to the mehfil when the video is already a Bayāz recording.
  cache.recordingByVideo = new Map((recs?.items || []).filter((r) => r.external_id).map((r) => [String(r.external_id), r.id]));
  const list = el('div');

  const draw = (items) => {
    if (!items.length) {
      setChildren(list, el('p', { class: 'quiet-state', text: 'No channels saved yet — add one below to browse its recordings.' }));
      return;
    }
    setChildren(list, el('ul', { class: 'channel-list' }, items.map((ch) => channelCard(ch, { open: arg !== null && String(ch.id) === String(arg) }))));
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

  setChildren(main, 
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
    setChildren(panel, loading(refresh ? 'Asking YouTube for the latest uploads…' : 'Gathering videos…'));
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
        setChildren(listWrap, shown.length
          ? el('ul', { class: 'video-list' }, shown.map((r) => r.node))
          : el('p', { class: 'empty-line', text: `No video titles match “${q.trim()}”.` }));
      };

      const filter = items.length > 1 ? el('input', {
        type: 'search', class: 'video-filter', placeholder: 'Filter videos by title…',
        'aria-label': 'Filter videos by title', autocomplete: 'off', spellcheck: 'false',
        oninput: debounce((e) => applyFilter(e.target.value), 120),
      }) : null;

      setChildren(panel, 
        el('div', { class: 'videos-head' }, countLabel, refreshBtn),
        filter,
        items.length
          ? listWrap
          : el('p', { class: 'empty-line', text: refresh ? 'YouTube returned no videos for this channel.' : 'No videos cached yet — refresh from YouTube or sync the full catalog.' }));
      if (items.length) applyFilter('');
    } catch (err) {
      if (mine !== reqToken) return;
      setChildren(panel, errorState(err, () => loadVideos(refresh)));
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
  if (stored > 0) {
    const recId = cache.recordingByVideo.get(String(v.video_id || ''));
    const title = `${stored} ${stored === 1 ? 'verse' : 'verses'} stored in Bayāz${recId ? ' — open the mehfil' : ''}`;
    badges.push(recId
      ? el('a', { class: 'badge vstat stored', href: `#/recording/${encodeURIComponent(recId)}`, title, text: `Stored · ${stored} →` })
      : el('span', { class: 'badge vstat stored', title, text: `Stored · ${stored}` }));
  }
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
    setChildren(body, 
      channelProgressSection(ov, channels, syncOne),
      storehouseSection(ov),
      coverageSection(ov, data?.scripts || {}, data?.coverage || {}, data?.attribution || []),
      lovedSection(data?.top_poets || [], data?.top_motifs || [], data?.most_loved || []));
    main.querySelectorAll('[data-sync]').forEach((b) => { b.disabled = busy; });
  };

  setChildren(main, 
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
    setChildren(result);
    try {
      const data = await api('/youtube/inspect', { method: 'POST', body: { url: raw } });
      current = data;
      const segs = Array.isArray(data?.segments) ? data.segments : [];
      const folded = segs.length - (data.subtitle_groups?.length ?? segs.length);
      status.textContent = segs.length
        ? `${segs.length} subtitle cues${folded ? ` · ${folded} repeats or partial lines folded` : ''}`
        : 'No human subtitles found. Use the video details and enter the verse below.';
      setChildren(result, videoSummary(data, () => applyDetails(data)));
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
      setChildren(list, ...rows.map((r) => r.li));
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
    setChildren(result);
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

  setChildren(main, 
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

    // j / k step through verses in a poem or mehfil.
    if ((ev.key === 'j' || ev.key === 'k') && !typing && !ev.metaKey && !ev.ctrlKey && !ev.altKey && activeReader) {
      ev.preventDefault();
      activeReader.step(ev.key === 'j' ? 1 : -1);
      return;
    }

    if (ev.key === 'Escape') {
      let closed = false;
      document.querySelectorAll('details.inline-form[open], details.export-menu[open]').forEach((d) => { d.open = false; closed = true; });
      if (!closed && activeReader?.isSheetOpen() && isSheetLayout()) { activeReader.closeSheet(); closed = true; }
      if (closed && typing) t.blur();
      else if (!closed && typing && t.id === 'library-search' && t.value) { t.value = ''; t.dispatchEvent(new Event('input')); }
    }
  });

  // Sticky panels sit just below the masthead, whatever its height after wrapping.
  const mast = document.querySelector('.masthead');
  if (mast) {
    const measure = () => document.documentElement.style.setProperty('--mast-h', `${Math.ceil(mast.getBoundingClientRect().height)}px`);
    measure();
    if (typeof ResizeObserver === 'function') new ResizeObserver(measure).observe(mast);
  }
}

initChrome();
window.addEventListener('hashchange', route);
route();
