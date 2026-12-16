'use strict';
// Shared UI for GitHub Pages (static demo) and the ClaimBack server.
// The deterministic checks (checks.js) run in the browser, so editing a fact recomputes instantly.
const $ = id => document.getElementById(id);
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
const KEYS = ['policy', 'letter', 'bill'];
const MAX_FILE = 8 * 1024 * 1024;
const CC = window.ClaimChecks;

// ---------------------------------------------------------------- text matching (mirrors backend/textutil.py)
function norm(s) {
  return (s || '').normalize('NFKC')
    .replace(/[‘’]/g, "'").replace(/[“”]/g, '"')
    .replace(/[–—]/g, '-').replace(/­/g, '')
    .replace(/(?<=[\p{L}\p{N}_])-\s+(?=[\p{L}\p{N}_])/gu, '-')
    .replace(/\s+/g, ' ').trim().toLowerCase();
}
function pages(text) {
  text = (text || '').replace(/\r\n?/g, '\n');
  const parts = text.split(/^=== PAGE (\d+) ===[ \t]*$/m);
  if (parts.length > 1) { const out = []; for (let i = 1; i < parts.length; i += 2) out.push({ page: +parts[i], text: parts[i + 1].trim() }); return out; }
  return [{ page: 1, text: text.trim() }];
}
const flat = pgs => norm(pgs.map(p => p.text).join(' '));
function findQuote(quote, pgs) {
  const q = norm(quote); if (q.length < 20) return null;
  const n = pgs.map(p => norm(p.text));
  for (let i = 0; i < n.length; i++) if (n[i].includes(q)) return pgs[i].page;
  for (let i = 0; i < n.length - 1; i++) if ((n[i] + ' ' + n[i + 1]).includes(q)) return pgs[i].page;
  return null;
}
function verify(grounds, pgs) {
  for (const g of grounds) {
    const page = findQuote(g.clause_quote, pgs);
    g.verified = page !== null;
    if (page !== null) { g.clause_page = page; delete g.note; }
    else { g.strength = 'weak'; g.note = 'This clause was not found word for word in your policy. Treat the ground as unverified.'; }
  }
  return grounds;
}
function quoteRegex(quote) {
  const tokens = quote.trim().split(/\s+/).map(t => [...t].map(c => {
    if ("'‘’".includes(c)) return "['‘’]";
    if ('"“”'.includes(c)) return '["“”]';
    if ('-–—'.includes(c)) return '[-–—]';
    return c.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }).join(''));
  return new RegExp(tokens.join('\\s+'), 'i');
}
function highlight(text, quote) {
  const pre = el('pre', 'page'), m = quoteRegex(quote).exec(text);
  if (!m) { pre.textContent = text; return pre; }
  pre.append(text.slice(0, m.index), el('mark', null, m[0]), text.slice(m.index + m[0].length));
  return pre;
}

// ---------------------------------------------------------------- server detection and samples
// API is null (no server), '' (server on the same origin) or a base URL. Always compare with null, never test truthiness.
let API = null, LIVE = false, SAMPLES = null;
const FILES = {};
const sampleReady = fetch('sample.json').then(r => r.json()).then(d => (SAMPLES = d.samples)).catch(() => null);

async function detectApi() {
  const base = (window.CLAIMBACK_API || '').replace(/\/$/, '');
  try {
    const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 4000);
    const r = await fetch(base + '/api/health', { signal: ctl.signal }); clearTimeout(t);
    const j = r.ok ? await r.json() : null;
    if (j && j.ok === true) { API = base; LIVE = !!j.live_mode; }
  } catch (e) { /* static mode */ }
  $('modeNote').textContent = API === null
    ? 'Static demo. Only the two samples can be analysed here, but you can edit any fact and watch the checks update. Run the server (see the README) to analyse your own documents.'
    : (LIVE ? 'Connected to the ClaimBack server. Your own documents get computed checks plus an AI layer for the letter.'
      : 'Connected to the ClaimBack server. Your own documents get computed checks and a drafted letter (no AI key is set).');
  $('rebuildBtn').classList.toggle('hidden', API === null);
  $('rebuildNote').textContent = API === null ? 'The letter is not rebuilt on this static page.' : '';
}
const apiReady = detectApi();

function showError(msg) { $('error').textContent = msg; }
function detailText(j, fallback) {
  const d = j && j.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) return d.map(x => x.msg).join(' ');
  return fallback;
}

// ---------------------------------------------------------------- state and painting
const state = { d: null, facts: {}, orig: {}, clauses: {}, cited: [], pages: [], ai: [], edited: false };

function overallAssessment(reasons) {
  if (!reasons.length) return "We could not find the insurer's reasons in the letter. Check that you pasted the whole letter.";
  const label = s => reasons.filter(r => s.includes(r.status)).map(r => r.label);
  const won = label(['rebutted']), lost = label(['insurer_right']), other = label(['unknown', 'unchecked']);
  const parts = [];
  if (won.length) parts.push('Your policy contradicts the insurer on: ' + won.join(', ') + '.');
  if (lost.length) parts.push('On ' + lost.join(', ') + ' the insurer appears to be right, so the claim may still fail even if the other points succeed.');
  if (other.length) parts.push('Not checked by the rules: ' + other.join(', ') + '.');
  return parts.join(' ');
}

const BADGE = {
  rebutted: s => (s === 'arguable' ? ['arguable', 'Arguable'] : ['won', 'Contradicted by your policy']),
  insurer_right: () => ['lost', 'Insurer appears right'],
  unknown: () => ['neutral', 'Could not check'],
  unchecked: () => ['neutral', 'Not checked by the rules'],
};

function renderScoreboard(reasons) {
  const box = $('scoreboard'); box.replaceChildren();
  if (!reasons.length) { box.append(Object.assign(el('div', 'row'), {})); box.firstChild.append(el('span', 'detail', 'No reasons were found in the letter.')); return; }
  for (const r of reasons) {
    const [cls, text] = BADGE[r.status](r.strength);
    const row = el('div', 'row'), b = el('span', 'badge ' + cls, text);
    row.append(el('b', null, r.label), b, el('span', 'detail', r.detail));
    box.append(row);
  }
}

function gapText(a, b) {
  const days = CC.diffDays(a, b);
  if (days < 1) return 'same day';
  if (days < 60) return days + (days === 1 ? ' day' : ' days');
  const months = CC.monthsBetween(a, b);
  return months + ' months';
}
function renderTimeline(f) {
  const ev = [], add = (iso, label, kind, order) => { const d = iso ? CC.parseIso(iso) : null; if (d) ev.push({ d, label, kind, order }); };
  const inc = f.inception ? CC.parseIso(f.inception) : null;
  const adm = f.admission ? CC.parseIso(f.admission) : null;
  add(f.condition_since, 'Condition first recorded (month)', 'info', 0);
  add(f.inception, 'Cover began', 'event', 1);
  if (inc && f.ped_waiting_months != null) {
    const end = CC.addMonths(inc, f.ped_waiting_months);
    add(`${end.y}-${String(end.m).padStart(2, '0')}-${String(end.d).padStart(2, '0')}`, `Waiting period ends (${f.ped_waiting_months} months)`,
      adm && CC.key(adm) >= CC.key(end) ? 'good' : 'warn', 2);
  }
  add(f.admission, 'Admitted', 'event', 3);
  const hi = f.hospital_intimation, ii = f.insurer_intimation;
  if (hi && ii && hi === ii) add(ii, 'Insurer informed (hospital and insurer agree)', 'event', 4);
  else { add(hi, 'Hospital says it informed the insurer', 'event', 4); add(ii, 'Insurer says it was told', 'event', 5); }
  if (adm && f.intimation_window_hours != null) {
    const end = CC.addMonths(adm, 0); const t = Date.UTC(end.y, end.m - 1, end.d) + Math.floor(f.intimation_window_hours / 24) * 86400000;
    const w = new Date(t); add(`${w.getUTCFullYear()}-${String(w.getUTCMonth() + 1).padStart(2, '0')}-${String(w.getUTCDate()).padStart(2, '0')}`,
      `Intimation window ends (${f.intimation_window_hours} hours)`, 'info', 6);
  }
  add(f.discharge, 'Discharged', 'event', 7);
  add(f.letter_date, "Insurer's letter", 'event', 8);
  ev.sort((x, y) => CC.key(x.d) - CC.key(y.d) || x.order - y.order);
  const ol = $('timeline'); ol.replaceChildren();
  ev.forEach((e, i) => {
    if (i > 0) ol.append(el('li', 'gap', gapText(ev[i - 1].d, e.d)));
    const li = el('li', 'ev ' + e.kind); li.append(el('span', 'd', CC.fmtDate(e.d)), el('span', 'l', e.label)); ol.append(li);
  });
  $('timeline').closest('.noprint').classList.toggle('hidden', ev.length < 2);
  const h = $('timeline').previousElementSibling; if (h) h.classList.toggle('hidden', ev.length < 2);
}

const RATE_NOTE = { strong: 'The policy clearly contradicts the insurer', arguable: 'Depends on facts you must show', weak: 'Unlikely to succeed alone' };
function renderGrounds(grounds) {
  const g = $('grounds'); g.replaceChildren();
  if (!grounds.length) g.append(el('p', 'sub', 'No grounds were found.'));
  for (const x of grounds) {
    const row = el('div', 'ground');
    const r = el('div', 'rate ' + x.strength, x.strength[0].toUpperCase() + x.strength.slice(1)); r.append(el('small', null, RATE_NOTE[x.strength] || ''));
    const body = el('div'), h = el('h3', null, x.title);
    if (x.source === 'ai') h.append(el('span', 'tag', 'AI'));
    body.append(h, el('p', null, x.finding), el('blockquote', null, x.clause_quote || '(no clause quoted)'));
    body.append(x.verified
      ? el('div', 'proof ok', `✓ Found word for word in your policy, page ${x.clause_page}${x.clause_ref ? ' (' + x.clause_ref + ')' : ''}`)
      : el('div', 'proof bad', '✗ ' + (x.note || 'Unverified')));
    if (x.evidence_from_documents) body.append(el('p', 'evidence', 'Evidence: ' + x.evidence_from_documents));
    if (x.computation && x.computation.length) {
      const dt = el('details', 'work'); dt.append(el('summary', null, 'Show the working'));
      const ol = el('ol'); x.computation.forEach(c => ol.append(el('li', null, c))); dt.append(ol); body.append(dt);
    }
    if (x.verified) {
      const label = `Show page ${x.clause_page}`, b = el('button', 'linkbtn', label); let box = null;
      b.type = 'button';
      b.onclick = () => {
        if (box) { box.remove(); box = null; b.textContent = label; return; }
        const pg = state.pages.find(p => p.page === x.clause_page);
        box = highlight(pg ? pg.text : '', x.clause_quote); body.append(box); b.textContent = 'Hide page';
      };
      body.append(b);
    }
    row.append(r, body); g.append(row);
  }
}

function renderConsistency(list) {
  const box = $('consistency'); box.replaceChildren();
  const order = { mismatch: 0, unknown: 1, ok: 2 }, label = { mismatch: ['lost', 'Mismatch'], unknown: ['neutral', 'Not checked'], ok: ['won', 'Matches'] };
  [...list].sort((a, b) => order[a.status] - order[b.status]).forEach(c => {
    const row = el('div', 'row'); row.append(el('b', null, c.label), el('span', 'badge ' + label[c.status][0], label[c.status][1]), el('span', 'detail', c.detail)); box.append(row);
  });
}

function paint() {
  const checks = CC.runChecks(state.facts, state.clauses, state.cited);
  const settled = new Set(checks.reasons.filter(r => r.status === 'rebutted' || r.status === 'insurer_right').map(r => r.category));
  const grounds = checks.grounds.concat(state.ai.filter(g => !settled.has(g.category)));
  verify(grounds, state.pages);
  const counts = { strong: 0, arguable: 0, weak: 0 }; grounds.forEach(g => { counts[g.strength]++; });
  const ver = grounds.filter(g => g.verified).length;
  $('tally').textContent = grounds.length
    ? `${grounds.length} ${grounds.length === 1 ? 'ground' : 'grounds'} found (${counts.strong} strong, ${counts.arguable} arguable, ${counts.weak} weak). ${ver} of ${grounds.length} cited clauses found word for word in your policy.`
    : "No grounds found. The insurer's reasoning may be consistent with your policy, or a fact below needs correcting.";

  renderScoreboard(checks.reasons);
  const v = $('verdict'); v.replaceChildren();
  const dl = el('dl'), d = state.d;
  const assessment = d.mode === 'ai' && !state.edited ? d.overall_assessment : overallAssessment(checks.reasons);
  [['Insurer says', d.rejection_reason], ['Amount', d.claimed_amount], ['Our read', assessment]].forEach(([k, x]) => dl.append(el('dt', null, k), el('dd', null, x || '')));
  v.append(dl);
  renderTimeline(state.facts);
  renderGrounds(grounds);
  const pts = $('points'); pts.replaceChildren(); checks.points.forEach(p => pts.append(el('li', null, p)));
  $('pointsBox').classList.toggle('hidden', !checks.points.length);
  renderConsistency(checks.consistency);
  const as = $('assumptions'); as.replaceChildren();
  checks.assumptions.concat((d.assumptions || []).filter(a => /day\/month\/year/.test(a))).forEach(a => as.append(el('li', null, a)));
}

// ---------------------------------------------------------------- facts form
function parseField(type, raw) {
  if (type === 'date') return raw || null;
  if (type === 'int') return raw === '' ? null : Math.max(0, parseInt(raw, 10));
  return raw === '' ? null : raw === 'true';
}
function renderFacts() {
  const box = $('facts'); box.replaceChildren();
  let timer = null;
  for (const info of state.d.fact_info.filter(i => i.editable)) {
    const wrap = el('div', 'field'), id = 'f_' + info.key, label = el('label', null, info.label); label.htmlFor = id;
    let input;
    if (info.type === 'bool') {
      input = el('select'); [['', 'Not known'], ['true', 'Yes'], ['false', 'No']].forEach(([v, t]) => { const o = el('option', null, t); o.value = v; input.append(o); });
      const cur = state.facts[info.key]; input.value = cur === true ? 'true' : cur === false ? 'false' : '';
    } else {
      input = el('input'); input.type = info.type === 'date' ? 'date' : 'number'; if (info.type === 'int') input.min = '0';
      input.value = state.facts[info.key] == null ? '' : String(state.facts[info.key]);
    }
    input.id = id;
    const src = el('div', 'src');
    const note = () => {
      const orig = state.orig[info.key], cur = state.facts[info.key];
      wrap.classList.toggle('edited', cur !== orig);
      wrap.classList.toggle('empty', cur == null);
      src.textContent = cur !== orig ? (orig == null ? 'Entered by you' : 'Changed by you. It was read from the documents as ' + String(orig))
        : info.source ? `From the ${info.source}${info.page ? ', page ' + info.page : ''}` : 'Not found. Enter it to run the checks that need it.';
    };
    if (info.snippet) wrap.title = info.snippet;
    input.addEventListener('input', () => {
      state.facts[info.key] = parseField(info.type, input.value); state.edited = true; note();
      clearTimeout(timer); timer = setTimeout(paint, 120);
    });
    note(); wrap.append(label, input, src); box.append(wrap);
  }
}

// ---------------------------------------------------------------- results
function render(d) {
  state.d = d; state.facts = { ...d.facts }; state.orig = { ...d.facts }; state.clauses = d.clauses || {}; state.cited = d.cited || [];
  state.pages = d.policy_pages || []; state.ai = (d.grounds || []).filter(g => g.source === 'ai'); state.edited = false;
  const nb = $('notices'); nb.replaceChildren(); (d.notices || []).forEach(n => nb.append(el('div', 'notice', n)));
  renderFacts(); paint();
  $('rebuildNote').textContent = API === null ? 'The letter is not rebuilt on this static page.' : '';
  $('letter').value = d.letter || '';
  const st = $('steps'); st.replaceChildren();
  for (const e of d.escalation || []) { const li = el('li'); li.append(el('b', null, e.step), el('span', null, e.detail), el('div', 'note', 'When: ' + e.when)); st.append(li); }
  $('disclaimer').textContent = d.disclaimer || '';
  $('waitDays').value = state.facts.grievance_days || 15;
  $('icsNote').textContent = state.facts.grievance_days ? 'Uses the reply time in your policy.' : "Your policy's reply time was not found, so 15 days is assumed. Change it if your policy says otherwise.";
  $('sendDate').value = new Date().toISOString().slice(0, 10);
  $('results').classList.add('on');
  $('results').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// ---------------------------------------------------------------- actions
async function loadSample(c) {
  await sampleReady;
  if (!SAMPLES) { showError('The sample files could not be loaded. Refresh the page and try again.'); return false; }
  KEYS.forEach(k => { $(k + '_text').value = SAMPLES[c][k]; FILES[k] = null; $(k + '_fname').textContent = ''; $(k + '_file').value = ''; });
  return true;
}

async function run() {
  showError(''); $('status').textContent = 'Checking…'; $('goBtn').disabled = true; $('heroRun').disabled = true;
  try {
    await Promise.all([sampleReady, apiReady]);
    const text = Object.fromEntries(KEYS.map(k => [k, $(k + '_text').value]));
    if (KEYS.some(k => !text[k].trim() && !FILES[k])) throw new Error('Add all three documents, or load a sample.');
    const language = $('language').value;

    if (API !== null) {
      const fd = new FormData();
      KEYS.forEach(k => { if (FILES[k]) fd.append(k + '_file', FILES[k]); else fd.append(k + '_text', text[k]); });
      fd.append('language', language);
      let r;
      try { r = await fetch(API + '/api/analyze', { method: 'POST', body: fd }); }
      catch (e) { throw new Error('Could not reach the ClaimBack server. Check your connection and try again.'); }
      const j = await r.json().catch(() => null);
      if (!r.ok) throw new Error(detailText(j, `The server returned an error (${r.status}). Try again in a minute.`));
      render(j); return;
    }

    if (!SAMPLES) throw new Error('The sample files could not be loaded. Refresh the page and try again.');
    const match = Object.keys(SAMPLES).find(c => KEYS.every(k => flat(pages(text[k])) === flat(pages(SAMPLES[c][k]))));
    if (!match) throw new Error('This static page can only analyse the two samples. To analyse your own documents, run ClaimBack with the server (see the README) or set the server address in config.js.');
    const d = JSON.parse(JSON.stringify(SAMPLES[match].result));
    d.notices = language !== 'English' ? [`The rule-based letter is in English. The AI analysis writes it in ${language} when the server has an API key.`] : [];
    render(d);
  } catch (e) { showError(e.message); }
  finally { $('status').textContent = ''; $('goBtn').disabled = false; $('heroRun').disabled = false; }
}

KEYS.forEach(k => {
  $(k + '_text').addEventListener('input', () => { FILES[k] = null; $(k + '_fname').textContent = ''; });
  $(k + '_file').addEventListener('change', async e => {
    const f = e.target.files[0]; FILES[k] = null; $(k + '_fname').textContent = ''; showError('');
    if (!f) return;
    const reject = m => { showError(m); e.target.value = ''; };
    if (f.size > MAX_FILE) return reject('That file is larger than 8 MB.');
    if (/\.txt$/i.test(f.name)) { $(k + '_text').value = await f.text(); $(k + '_fname').textContent = f.name; }
    else if (/\.pdf$/i.test(f.name)) {
      await apiReady;
      if (API === null) return reject('Reading PDFs needs the ClaimBack server. Paste the text here, or run the server (see the README).');
      FILES[k] = f; $(k + '_fname').textContent = f.name + ' (read on the server)';
    } else reject('Choose a PDF or .txt file.');
  });
});

$('sampleA').onclick = async () => { if (await loadSample('a')) $('status').textContent = 'Sample A loaded. Select "Check my claim".'; };
$('sampleB').onclick = async () => { if (await loadSample('b')) $('status').textContent = 'Sample B loaded. Select "Check my claim".'; };
$('goBtn').onclick = run;
$('heroRun').onclick = async () => { if (await loadSample('a')) run(); };
$('resetBtn').onclick = () => { state.facts = { ...state.orig }; state.edited = false; renderFacts(); paint(); };
$('rebuildBtn').onclick = async () => {
  $('rebuildNote').textContent = 'Rebuilding…';
  try {
    const r = await fetch(API + '/api/rules', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ facts: state.facts, clauses: state.clauses, cited: state.cited }) });
    const j = await r.json().catch(() => null);
    if (!r.ok) throw new Error(detailText(j, 'The server could not rebuild the letter.'));
    $('letter').value = j.letter || '';
    const st = $('steps'); st.replaceChildren();
    for (const e of j.escalation || []) { const li = el('li'); li.append(el('b', null, e.step), el('span', null, e.detail), el('div', 'note', 'When: ' + e.when)); st.append(li); }
    $('rebuildNote').textContent = j.letter ? 'Letter rebuilt from the facts above.' : 'No grounds with these facts, so no letter was drafted.';
  } catch (e) { $('rebuildNote').textContent = e.message; }
};
$('copyBtn').onclick = async () => {
  const t = $('letter'); let ok = false;
  try { await navigator.clipboard.writeText(t.value); ok = true; } catch (e) { t.select(); try { ok = document.execCommand('copy'); } catch (e2) { /* ignore */ } }
  $('copyBtn').textContent = ok ? 'Copied' : 'Select the text and copy it'; setTimeout(() => ($('copyBtn').textContent = 'Copy letter'), 2000);
};
$('dlBtn').onclick = () => {
  const a = document.createElement('a'), url = URL.createObjectURL(new Blob([$('letter').value], { type: 'text/plain' }));
  a.href = url; a.download = 'appeal-letter.txt'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
};
$('printBtn').onclick = () => { $('letterPrint').textContent = $('letter').value; window.print(); };

// ---------------------------------------------------------------- calendar reminder (.ics)
function makeIcs(sendIso, days) {
  const s = CC.parseIso(sendIso); if (!s) return null;
  const pad = n => String(n).padStart(2, '0'), ymd = t => { const x = new Date(t); return `${x.getUTCFullYear()}${pad(x.getUTCMonth() + 1)}${pad(x.getUTCDate())}`; };
  const due = Date.UTC(s.y, s.m - 1, s.d) + days * 86400000, now = new Date();
  const stamp = `${now.getUTCFullYear()}${pad(now.getUTCMonth() + 1)}${pad(now.getUTCDate())}T${pad(now.getUTCHours())}${pad(now.getUTCMinutes())}${pad(now.getUTCSeconds())}Z`;
  return ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//ClaimBack//EN', 'BEGIN:VEVENT', `UID:claimback-${now.getTime()}@claimback`, `DTSTAMP:${stamp}`,
    `DTSTART;VALUE=DATE:${ymd(due)}`, `DTEND;VALUE=DATE:${ymd(due + 86400000)}`, 'SUMMARY:Follow up: insurer reply to your ClaimBack grievance is due',
    'DESCRIPTION:If there is no satisfactory reply\\, consider approaching the Insurance Ombudsman. Check the current rules and time limits on the official website first.',
    'END:VEVENT', 'END:VCALENDAR'].join('\r\n');
}
$('icsBtn').onclick = () => {
  const days = parseInt($('waitDays').value, 10), ics = Number.isFinite(days) && days > 0 ? makeIcs($('sendDate').value, days) : null;
  if (!ics) { $('icsNote').textContent = 'Enter the date you will send the letter and the number of days to wait.'; return; }
  const a = document.createElement('a'), url = URL.createObjectURL(new Blob([ics], { type: 'text/calendar' }));
  a.href = url; a.download = 'claimback-reminder.ics'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
};
