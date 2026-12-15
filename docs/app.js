'use strict';
// Shared UI for GitHub Pages (static demo) and the ClaimBack server (live analysis).
const $ = id => document.getElementById(id);
const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
const KEYS = ['policy', 'letter', 'bill'];
const MAX_FILE = 8 * 1024 * 1024;

// Mirrors backend/main.py norm(): keep the two in sync.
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
    if (page !== null) g.clause_page = page;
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

// ---- server detection
// API is null (no server), '' (server on the same origin) or a base URL. Always compare with null, never test truthiness.
let API = null, LIVE = false, SAMPLE = null;
const FILES = {};
const sampleReady = fetch('sample.json').then(r => r.json()).then(d => (SAMPLE = d)).catch(() => null);

async function detectApi() {
  const base = (window.CLAIMBACK_API || '').replace(/\/$/, '');
  try {
    const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 4000);
    const r = await fetch(base + '/api/health', { signal: ctl.signal }); clearTimeout(t);
    const j = r.ok ? await r.json() : null;
    if (j && j.ok === true) { API = base; LIVE = !!j.live_mode; }
  } catch (e) { /* static mode */ }
  $('modeNote').textContent = API !== null
    ? (LIVE ? 'Connected to the ClaimBack server. Your own documents are analysed with AI.' : 'Connected to a ClaimBack server without an AI key. Only the sample case works.')
    : 'Static demo. Only the sample case works here. Run the server (see the README) to analyse your own documents.';
}

function showError(msg) { $('error').textContent = msg; }
function detailText(j, fallback) {
  const d = j && j.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) return d.map(x => x.msg).join(' ');
  return fallback;
}

// ---- rendering
const LABEL = { strong: 'Strong', arguable: 'Arguable', weak: 'Weak' };
const NOTE = { strong: 'The policy clearly contradicts the insurer', arguable: 'Depends on facts you must show', weak: 'Unlikely to succeed alone' };

function render(d) {
  const pgs = d.policy_pages || [];
  const nb = $('notices'); nb.replaceChildren();
  for (const n of d.notices || []) nb.append(el('div', 'notice', n));

  const counts = { strong: 0, arguable: 0, weak: 0 };
  d.grounds.forEach(g => { counts[g.strength] = (counts[g.strength] || 0) + 1; });
  const ver = d.grounds.filter(g => g.verified).length;
  $('tally').textContent = d.grounds.length
    ? `${d.grounds.length} grounds found (${counts.strong} strong, ${counts.arguable} arguable, ${counts.weak} weak). ${ver} of ${d.grounds.length} cited clauses found word for word in your policy.`
    : 'No grounds found. The insurer\'s reasoning may be consistent with your policy.';

  const v = $('verdict'); v.replaceChildren();
  const dl = el('dl');
  [['Insurer says', d.rejection_reason], ['Amount', d.claimed_amount], ['Our read', d.overall_assessment]].forEach(([k, x]) => { dl.append(el('dt', null, k), el('dd', null, x || '')); });
  v.append(dl);

  const g = $('grounds'); g.replaceChildren();
  for (const x of d.grounds) {
    const row = el('div', 'ground');
    const r = el('div', 'rate ' + x.strength, LABEL[x.strength] || x.strength); r.append(el('small', null, NOTE[x.strength] || ''));
    const body = el('div');
    body.append(el('h3', null, x.title), el('p', null, x.finding), el('blockquote', null, x.clause_quote || ''));
    body.append(x.verified
      ? el('div', 'proof ok', `✓ Found word for word in your policy, page ${x.clause_page}${x.clause_ref ? ' (' + x.clause_ref + ')' : ''}`)
      : el('div', 'proof bad', '✗ ' + (x.note || 'Unverified')));
    if (x.evidence_from_documents) body.append(el('p', 'evidence', 'Evidence: ' + x.evidence_from_documents));
    if (x.verified) {
      const label = `Show page ${x.clause_page}`, b = el('button', 'linkbtn', label); let box = null;
      b.type = 'button';
      b.onclick = () => {
        if (box) { box.remove(); box = null; b.textContent = label; return; }
        const pg = pgs.find(p => p.page === x.clause_page);
        box = highlight(pg ? pg.text : '', x.clause_quote); body.append(box); b.textContent = 'Hide page';
      };
      body.append(b);
    }
    row.append(r, body); g.append(row);
  }

  $('letter').value = d.letter || '';
  const st = $('steps'); st.replaceChildren();
  for (const e of d.escalation || []) { const li = el('li'); li.append(el('b', null, e.step), el('span', null, e.detail), el('div', 'note', 'When: ' + e.when)); st.append(li); }
  $('disclaimer').textContent = (d.disclaimer || '') + (d.mode === 'demo' ? ' This result is the prepared analysis for the sample case; the clause checks ran on the actual text just now.' : '');
  $('results').classList.add('on');
  $('results').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// ---- actions
async function loadSample() {
  await sampleReady;
  if (!SAMPLE) { showError('The sample files could not be loaded. Refresh the page and try again.'); return false; }
  KEYS.forEach(k => { $(k + '_text').value = SAMPLE[k]; FILES[k] = null; $(k + '_fname').textContent = ''; $(k + '_file').value = ''; });
  return true;
}

async function run() {
  showError(''); $('status').textContent = 'Checking…'; $('goBtn').disabled = true; $('heroRun').disabled = true;
  try {
    await Promise.all([sampleReady, apiReady]);
    const text = Object.fromEntries(KEYS.map(k => [k, $(k + '_text').value]));
    if (KEYS.some(k => !text[k].trim() && !FILES[k])) throw new Error('Add all three documents, or load the sample case.');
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

    if (!SAMPLE) throw new Error('The sample files could not be loaded. Refresh the page and try again.');
    const isSample = KEYS.every(k => flat(pages(text[k])) === flat(pages(SAMPLE[k])));
    if (!isSample) throw new Error('This static page can only check the sample case. To check your own documents, run ClaimBack with the server (see the README) or set the server address in config.js.');
    const d = JSON.parse(JSON.stringify(SAMPLE.demo)); d.mode = 'demo';
    const pgs = pages(text.policy);
    d.grounds = verify(d.grounds, pgs); d.policy_pages = pgs; d.notices = [];
    if (language !== 'English') d.notices.push(`The sample letter is shown in English. Live analysis writes the letter in ${language}.`);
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

$('sampleBtn').onclick = async () => { if (await loadSample()) $('status').textContent = 'Sample loaded. Select "Check my claim".'; };
$('goBtn').onclick = run;
$('heroRun').onclick = async () => { if (await loadSample()) run(); };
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

const apiReady = detectApi();
