import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Ring, envelope } from '../ui/src/live/data.ts';
test('ring overwrites oldest points and envelope preserves spike and dropout', () => {
  const r = new Ring(10);
  for (let i = 0; i < 30; i++) r.push({ mv: i === 24 ? 999 : i === 21 ? null : i });
  const rows = r.list();
  assert.equal(rows.length, 10);
  assert.equal(rows[0].mv, 20);
  assert.deepEqual(envelope(rows, 'mv', 1), [0, 1, 4]);
});
test('a narrow bin keeps invalid input and a non-extreme failed reading', () => {
  const rows = [{ mv: 1800 }, { mv: 1850, status: 'FAIL' }, { mv: 1900, quality: 'invalid' }, { mv: 2000 }];
  assert.deepEqual(envelope(rows, 'mv', 1), [0, 1, 2, 3]);
});
