/* Deterministic checks: a line-for-line port of backend/rules.py run_checks().
 * tests/vectors.json (generated from the Python code) must give identical output here: see tests/js/checks.test.mjs.
 * Used by the browser to recompute verdicts when a fact is edited. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.ClaimChecks = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const CAT_LABEL = {
    pre_existing: 'Pre-existing disease', waiting_period: 'Waiting period', room_rent: 'Room rent limit',
    intimation: 'Late intimation', documents: 'Missing documents', non_payable: 'Non-payable items',
    lapse: 'Policy lapse', other: 'Other reason',
  };
  const TITLES = new Set(['mr', 'mrs', 'ms', 'shri', 'smt', 'dr', 'mister', 'miss', 'master', 'sri', 'sh']);

  // ---- helpers (mirrors of the Python helpers)
  function parseIso(s) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s));
    if (!m) return null;
    const y = +m[1], mo = +m[2], d = +m[3], t = new Date(Date.UTC(y, mo - 1, d));
    if (t.getUTCFullYear() !== y || t.getUTCMonth() !== mo - 1 || t.getUTCDate() !== d) return null;
    return { y, m: mo, d };
  }
  const key = d => d.y * 10000 + d.m * 100 + d.d;
  const fmtDate = d => String(d.d).padStart(2, '0') + ' ' + MONTHS[d.m - 1] + ' ' + d.y;
  const fmtMonth = d => MONTHS[d.m - 1] + ' ' + d.y;
  function inr(n) {
    n = Math.trunc(n);
    let s = String(Math.abs(n));
    if (s.length > 3) { const head = s.slice(0, -3), tail = s.slice(-3); s = head.replace(/(\d)(?=(\d\d)+$)/g, '$1,') + ',' + tail; }
    return 'Rs ' + (n < 0 ? '-' : '') + s;
  }
  function addMonths(d, n) {
    const total = d.m - 1 + n, y = d.y + Math.floor(total / 12), m = ((total % 12) + 12) % 12 + 1;
    const dim = new Date(Date.UTC(y, m, 0)).getUTCDate();
    return { y, m, d: Math.min(d.d, dim) };
  }
  const monthsBetween = (a, b) => (b.y - a.y) * 12 + (b.m - a.m) - (b.d < a.d ? 1 : 0);
  const diffDays = (a, b) => Math.round((Date.UTC(b.y, b.m - 1, b.d) - Date.UTC(a.y, a.m - 1, a.d)) / 86400000);
  const dOf = (f, k) => (f[k] ? parseIso(f[k]) : null);
  const missingText = items => 'Could not find: ' + items.join(', ') + '. Enter the missing value(s) in the facts box to run this check.';
  const res = (category, status, detail, ground, points, assumptions) => ({
    category, status, detail, ground: ground || null, points: points || [], assumptions: assumptions || [],
  });
  const ground = (category, title, strength, finding, clause, evidence, computation) => ({
    category, title, strength, finding, clause_ref: clause.ref, clause_quote: clause.quote,
    evidence_from_documents: evidence, computation, source: 'rules',
  });
  const missing = pairs => pairs.filter(p => p[1]).map(p => p[0]);

  // ---- the checks
  function checkPed(f, c, cited) {
    if (!cited.includes('pre_existing')) return null;
    const inc = dOf(f, 'inception'), adm = dOf(f, 'admission'), wait = f.ped_waiting_months, cl = c.ped_waiting;
    const miss = missing([['policy start date', inc === null], ['admission date', adm === null],
      ['waiting period in months', wait == null], ['the waiting-period clause', !cl]]);
    if (miss.length) return res('pre_existing', 'unknown', missingText(miss));
    if (key(adm) < key(inc)) return res('pre_existing', 'unknown', 'The admission date is before the policy start date. Check both dates.');
    const end = addMonths(inc, wait), elapsed = monthsBetween(inc, adm);
    if (key(adm) >= key(end)) {
      const after = monthsBetween(end, adm), continuous = f.continuous_cover === true;
      let finding = 'The insurer relies on a pre-existing condition. Your policy excludes pre-existing diseases only until ' +
        wait + ' months of continuous coverage are complete. Cover began on ' + fmtDate(inc) + ', so that period ended on ' +
        fmtDate(end) + '. Admission on ' + fmtDate(adm) + ' was ' + elapsed + ' months after inception, ' + after +
        ' months after the waiting period ended.';
      if (!continuous) finding += ' This depends on your cover having been continuous.';
      const g = ground('pre_existing', 'The pre-existing disease waiting period had already ended', continuous ? 'strong' : 'arguable', finding, cl,
        'Policy: cover began ' + fmtDate(inc) + '. Bill: admission ' + fmtDate(adm) + '.',
        ['Cover began on ' + fmtDate(inc) + '.', wait + ' months of continuous coverage ended on ' + fmtDate(end) + '.',
          'Admission on ' + fmtDate(adm) + ' is ' + elapsed + ' months after inception (' + after + ' months after the waiting period ended).']);
      const points = [], since = dOf(f, 'condition_since'), look = f.ped_lookback_months;
      if (since !== null && look != null && key(since) <= key(inc)) {
        const gap = monthsBetween(since, inc);
        if (gap <= look) points.push('Your records show the condition from ' + fmtMonth(since) + ', ' + gap + ' months before cover began. That is ' +
          'inside the ' + look + "-month look-back in your policy's definition, so it does count as pre-existing. " +
          'It does not end the matter, because the waiting period had already ended.');
      }
      const assumptions = continuous ? [] : ['Confirm your cover was renewed every year without a break. A lapse can restart the waiting period.'];
      return res('pre_existing', 'rebutted', 'Waiting period ended ' + fmtDate(end) + ', ' + after + ' months before admission.', g, points, assumptions);
    }
    return res('pre_existing', 'insurer_right',
      'Admission is ' + elapsed + ' months after inception, inside the ' + wait + '-month waiting period that runs to ' + fmtDate(end) + '.', null,
      ['On the pre-existing disease reason the insurer appears to be right. Admission on ' + fmtDate(adm) + ' was ' + elapsed +
        ' months after cover began, inside the ' + wait + '-month waiting period that ends on ' + fmtDate(end) + '. If you had earlier ' +
        'continuous cover that was ported to this policy, check whether the earlier start date should count.']);
  }

  function checkRoom(f, c, cited) {
    if (!cited.includes('room_rent')) return null;
    const limit = f.room_limit_per_day, rate = f.room_rate_per_day, cl = c.room_rent;
    const miss = missing([['the room rent limit in your policy', limit == null], ['the room rent charged per day in the bill', rate == null],
      ['the room-rent clause', !cl]]);
    if (miss.length) return res('room_rent', 'unknown', missingText(miss));
    if (rate <= limit) {
      const finding = 'The insurer says room rent exceeded the eligible limit. Your policy covers room rent up to ' + inr(limit) +
        ' per day and the hospital charged ' + inr(rate) + ' per day, so no room-rent deduction applies.';
      const g = ground('room_rent', 'Room rent was within the policy limit', 'strong', finding, cl,
        'Bill: ' + inr(rate) + ' per day. Policy: limit ' + inr(limit) + ' per day.',
        ['Charged ' + inr(rate) + ' per day against a limit of ' + inr(limit) + ' per day.']);
      return res('room_rent', 'rebutted', inr(rate) + ' per day is within the ' + inr(limit) + ' limit.', g);
    }
    const nights = f.room_nights, total = f.bill_total, prop = c.proportionate;
    const points = ['Room rent of ' + inr(rate) + ' per day is above the ' + inr(limit) + ' limit in your policy, so some reduction on the bill is fair.'];
    if (f.repudiated_in_full === true && prop) {
      let finding = 'Room rent of ' + inr(rate) + ' per day is above your policy limit of ' + inr(limit) + ' per day. Your policy allows only a ' +
        'proportionate deduction on other expenses, not rejection of the whole claim.';
      let comp = [], evidence = 'Bill: ' + inr(rate) + ' per day. Policy: limit ' + inr(limit) + ' per day.';
      if (nights != null && total != null && total >= rate * nights) {
        const roomTotal = rate * nights, other = total - roomTotal, reduced = Math.floor((2 * other * limit + rate) / (2 * rate)), payable = limit * nights + reduced;
        finding += ' On this bill that works out to about ' + inr(payable) + ' payable out of ' + inr(total) + ', an estimate that assumes ' +
          'all other expenses are reduced in proportion.';
        comp = ['Room rent charged: ' + nights + ' nights x ' + inr(rate) + ' = ' + inr(roomTotal) + '.',
          'Admissible room rent: ' + nights + ' nights x ' + inr(limit) + ' = ' + inr(limit * nights) + '.',
          'Other expenses of ' + inr(other) + ' are reduced in the ratio ' + inr(limit) + ' to ' + inr(rate) + ', giving ' + inr(reduced) + '.',
          'Estimated payable: ' + inr(payable) + ' out of ' + inr(total) + '.'];
        evidence = 'Bill: ' + inr(rate) + ' per day for ' + nights + ' nights, total ' + inr(total) + '. Policy: limit ' + inr(limit) + ' per day.';
      }
      const g = ground('room_rent', 'At most a proportionate deduction applies, not a full rejection', 'strong', finding, prop, evidence, comp);
      return res('room_rent', 'rebutted', 'Above the limit, but the policy allows only a proportionate deduction.', g, points);
    }
    return res('room_rent', 'insurer_right', inr(rate) + ' per day is above the ' + inr(limit) + ' limit.', null, points);
  }

  function checkIntimation(f, c, cited) {
    if (!cited.includes('intimation')) return null;
    const adm = dOf(f, 'admission'), told = dOf(f, 'insurer_intimation') || dOf(f, 'hospital_intimation');
    const win = f.intimation_window_hours, cl = c.intimation, relief = c.intimation_relief;
    const miss = missing([['admission date', adm === null], ['the intimation date', told === null],
      ['the intimation window in your policy', win == null], ['the intimation clause', !cl]]);
    if (miss.length) return res('intimation', 'unknown', missingText(miss));
    const days = diffDays(adm, told), hours = Math.max(days, 0) * 24;
    if (hours <= win) {
      const finding = 'The insurer says intimation was late. Your policy asks for intimation within ' + win + ' hours of admission. Admission ' +
        'was on ' + fmtDate(adm) + ' and intimation on ' + fmtDate(told) + ', about ' + hours + ' hours later, which is within the limit.';
      const g = ground('intimation', 'Intimation was within the policy time limit', 'strong', finding, cl,
        'Admission ' + fmtDate(adm) + '; intimation ' + fmtDate(told) + '.',
        ['Admission ' + fmtDate(adm) + ', intimation ' + fmtDate(told) + ': about ' + hours + ' hours against a ' + win + '-hour window.']);
      return res('intimation', 'rebutted', 'About ' + hours + ' hours, within the ' + win + '-hour window.', g);
    }
    if (relief) {
      const finding = 'Intimation reached the insurer on ' + fmtDate(told) + ', about ' + hours + ' hours after admission on ' + fmtDate(adm) +
        ', later than the ' + win + ' hours in your policy. However, your policy says delay alone is not a ground for rejection if earlier ' +
        'intimation was not reasonably possible. This depends on you showing why, so it is weaker than the other grounds.';
      const g = ground('intimation', 'Late intimation should not defeat the claim', 'arguable', finding, relief,
        'Admission ' + fmtDate(adm) + '; intimation ' + fmtDate(told) + '.',
        ['Admission ' + fmtDate(adm) + ', intimation ' + fmtDate(told) + ': about ' + hours + ' hours against a ' + win + '-hour window.',
          'The policy softens the rule if earlier intimation was not reasonably possible.']);
      return res('intimation', 'rebutted', 'About ' + hours + ' hours, late, but the policy softens the rule.', g);
    }
    return res('intimation', 'insurer_right', 'About ' + hours + ' hours, later than the ' + win + '-hour window.', null,
      ['Intimation on ' + fmtDate(told) + ' was about ' + hours + ' hours after admission, later than the ' + win + ' hours in your policy, ' +
        'and no clause excusing delay was found.']);
  }

  function nameTokens(s) {
    return new Set((s || '').toLowerCase().replace(/[^\p{L}\p{N}_\s]/gu, ' ').split(/\s+/).filter(t => t && !TITLES.has(t)));
  }
  const isSubset = (a, b) => [...a].every(x => b.has(x));
  function namesMatch(a, b) {
    const ta = nameTokens(a), tb = nameTokens(b);
    if (!ta.size || !tb.size) return null;
    return isSubset(ta, tb) || isSubset(tb, ta);
  }

  function checkConsistency(f) {
    const out = [], add = (label, status, detail) => out.push({ label, status, detail });
    let a = f.insured_name, b = f.patient_name;
    const mt = namesMatch(a, b);
    if (mt === null) add('Patient name', 'unknown', 'Could not read the insured name and the patient name.');
    else if (mt) add('Patient name', 'ok', 'The policy and the bill name the same person: ' + a + '.');
    else add('Patient name', 'mismatch', 'The policy names ' + a + ' but the bill names ' + b + '. Names that differ can cause rejections, so get the hospital or insurer to correct it.');
    a = (f.policy_no || '').trim().toLowerCase(); b = (f.letter_policy_no || '').trim().toLowerCase();
    if (!a || !b) add('Policy number', 'unknown', 'Could not read the policy number in both documents.');
    else if (a === b) add('Policy number', 'ok', 'The policy and the letter show the same number: ' + f.policy_no + '.');
    else add('Policy number', 'mismatch', 'The policy shows ' + f.policy_no + ' but the letter shows ' + f.letter_policy_no + '.');
    a = f.letter_claimed; b = f.bill_total;
    if (a == null || b == null) add('Amount claimed', 'unknown', 'Could not read the claimed amount and the bill total.');
    else if (a === b) add('Amount claimed', 'ok', 'The letter and the bill both show ' + inr(a) + '.');
    else add('Amount claimed', 'mismatch', 'The letter says ' + inr(a) + ' but the bill total is ' + inr(b) + '.');
    const s = f.bill_lines_sum, n = f.bill_lines_count, t = f.bill_total;
    if (s == null || t == null || (n || 0) < 3) add('Bill arithmetic', 'unknown', 'Could not add up the itemised bill.');
    else if (s === t) add('Bill arithmetic', 'ok', 'The ' + n + ' bill items add up to the stated total of ' + inr(t) + '.');
    else add('Bill arithmetic', 'mismatch', 'The ' + n + ' bill items add up to ' + inr(s) + ' but the stated total is ' + inr(t) + '.');
    [['Admission date', 'letter_admission', 'admission'], ['Discharge date', 'letter_discharge', 'discharge']].forEach(([label, k1, k2]) => {
      const x = dOf(f, k1), y = dOf(f, k2);
      if (x === null || y === null) add(label, 'unknown', 'Could not read the ' + label.toLowerCase() + ' in both the letter and the bill.');
      else if (key(x) === key(y)) add(label, 'ok', 'The letter and the bill both show ' + fmtDate(x) + '.');
      else add(label, 'mismatch', 'The letter says ' + fmtDate(x) + ' but the bill says ' + fmtDate(y) + '.');
    });
    const x = dOf(f, 'insurer_intimation'), y = dOf(f, 'hospital_intimation');
    if (x === null || y === null) add('Intimation date', 'unknown', "Could not compare the insurer's and the hospital's intimation dates.");
    else if (key(x) === key(y)) add('Intimation date', 'ok', 'The insurer and the hospital both say ' + fmtDate(x) + '.');
    else add('Intimation date', 'mismatch', 'The insurer says it was told on ' + fmtDate(x) + ' but the hospital says it informed the insurer on ' +
      fmtDate(y) + ". If the hospital's date is right, intimation was earlier than the insurer claims.");
    return out;
  }

  function runChecks(f, c, cited) {
    f = f || {}; c = c || {}; cited = Array.isArray(cited) ? cited.slice() : [];
    const results = [checkPed(f, c, cited), checkRoom(f, c, cited), checkIntimation(f, c, cited)].filter(Boolean);
    const byCat = {};
    results.forEach(r => { byCat[r.category] = r; });
    const reasons = cited.map(cat => {
      const r = byCat[cat];
      if (r) return { category: cat, label: CAT_LABEL[cat] || cat, status: r.status, detail: r.detail, strength: r.ground ? r.ground.strength : null };
      return { category: cat, label: CAT_LABEL[cat] || cat, status: 'unchecked',
        detail: "No rule check for this reason. Read the clause and the insurer's letter yourself, or use the AI analysis.", strength: null };
    });
    return {
      grounds: results.filter(r => r.ground).map(r => r.ground),
      points: results.flatMap(r => r.points),
      assumptions: results.flatMap(r => r.assumptions),
      reasons,
      consistency: checkConsistency(f),
    };
  }

  return { runChecks, CAT_LABEL, MONTHS, parseIso, fmtDate, fmtMonth, inr, addMonths, monthsBetween, diffDays, key };
});
