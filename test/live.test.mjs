import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Ring, axis, envelope, nearest, received, runs, seek, view } from '../ui/src/live/data.ts';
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
const frame = (at, quality = 'valid') => ({ at, quality });
test('axis keeps real spacing for uneven samples', () => {
  assert.deepEqual(axis([frame(0), frame(100), frame(60000)], 50), [0, 100, 60000]);
  assert.deepEqual(axis([], 50), []);
});
test('axis spaces untrusted timestamps between valid neighbours', () => {
  const rows = [frame(1000), frame(-9000, 'delayed'), frame(9e9, 'missing'), frame(1300), frame(0, 'out_of_order')];
  assert.deepEqual(axis(rows, 50), [1000, 1100, 1200, 1300, 1350]);
  assert.deepEqual(axis([frame(5, 'delayed'), frame(1000)], 50), [950, 1000]);
  assert.deepEqual(axis([frame(500, 'delayed'), frame(400, 'delayed')], 50), [500, 550]);
  assert.deepEqual(axis([frame(0), frame(40, 'disconnected'), frame(NaN, 'invalid')], 50), [0, 40, 90]);
});
test('axis never goes backwards', () => {
  const rows = Array.from({ length: 500 }, (_, i) =>
    frame((i * 7919) % 1000, ['valid', 'delayed', 'missing', 'out_of_order'][i % 4]),
  );
  const at = axis(rows, 50);
  assert.ok(at.every((t, i) => Number.isFinite(t) && (i === 0 || t >= at[i - 1])));
});
test('cursor picks the sample nearest in time', () => {
  const at = [0, 100, 60000];
  assert.deepEqual([-5, 40, 60, 29000, 31000, 99999].map((t) => nearest(at, t)), [0, 0, 1, 1, 2, 2]);
  assert.equal(seek(at, 100), 1);
  assert.equal(nearest([], 5), -1);
});
test('time bins stay bounded and keep a spike inside a burst', () => {
  const rows = Array.from({ length: 5000 }, (_, i) => ({ mv: i === 4321 ? 9999 : 2000, quality: 'valid' }));
  const at = rows.map((_, i) => (i < 4000 ? i : 4000 + (i - 4000) * 100));
  const points = envelope(rows, 'mv', 100, at);
  assert.ok(points.includes(4321) && points.length <= 505);
  assert.ok(points.every((p, i) => i === 0 || p > points[i - 1]));
  // The sparse tail covers most of the time span and must keep most of the bins.
  assert.ok(points.filter((p) => p >= 4000).length > 90);
});
test('received parses source time once', () => {
  const [p] = received(7, [{ seq: 1, time: '2026-01-01T00:00:01+00:00' }]);
  assert.equal(p.cursor, 7);
  assert.equal(p.at, Date.UTC(2026, 0, 1, 0, 0, 1));
  assert.deepEqual(received(1), []);
});
test('every valid sample is drawn when alternate sequence numbers are lost', () => {
  const rows = Array.from({ length: 10000 }, (_, i) => ({ seq: 2 * i + 1, mv: 2000, quality: 'valid' }));
  const points = envelope(rows, 'mv', 915, rows.map((_, i) => i));
  const found = runs(rows, 'mv', points);
  assert.ok(points.length > 900 && found.every((run) => run.length === 1));
  assert.deepEqual(found.flat(), points);
});
test('runs end at invalid readings and lost frames', () => {
  const rows = [1, 2, 3, 4, 5, 8].map((seq) => ({ seq, mv: 1, quality: seq === 3 ? 'missing' : 'valid' }));
  assert.deepEqual(runs(rows, 'mv', [0, 1, 2, 3, 4, 5]), [[0, 1], [3, 4], [5]]);
});
test('view keeps the samples around an empty or partial window', () => {
  assert.deepEqual(view([0, 60000], 50000, 60000), { from: 0, to: 2, first: 1, end: 2 });
  assert.deepEqual(view([0, 60000], 20000, 30000), { from: 0, to: 2, first: 1, end: 1 });
  assert.deepEqual(view([], 0, 0), { from: 0, to: 0, first: 0, end: 0 });
});
