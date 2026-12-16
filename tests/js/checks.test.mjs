// Parity test: docs/checks.js must reproduce the Python engine exactly (see tests/gen_vectors.py).
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const require = createRequire(import.meta.url);
const C = require('../../docs/checks.js');
const vectors = JSON.parse(readFileSync(new URL('../vectors.json', import.meta.url), 'utf8'));

for (const v of vectors) {
  test(v.name, () => {
    const got = JSON.parse(JSON.stringify(C.runChecks(v.facts, v.clauses, v.cited)));
    assert.deepStrictEqual(got, v.expected);
  });
}

test('helpers', () => {
  assert.equal(C.inr(18000000), 'Rs 1,80,00,000');
  assert.equal(C.inr(180000), 'Rs 1,80,000');
  assert.equal(C.inr(999), 'Rs 999');
  assert.equal(C.fmtDate(C.parseIso('2025-06-10')), '10 June 2025');
  assert.equal(C.parseIso('2025-02-30'), null);
  assert.equal(C.parseIso('2025-6-1'), null);
  assert.deepEqual(C.addMonths({ y: 2021, m: 1, d: 31 }, 1), { y: 2021, m: 2, d: 28 });
  assert.equal(C.monthsBetween({ y: 2021, m: 3, d: 1 }, { y: 2025, m: 6, d: 10 }), 51);
});
