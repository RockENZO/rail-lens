import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { boardGraph, impact, millivolts, parseSpecs, reviewRail } from '../src/engine.js';

const json = JSON.parse(await readFile(new URL('../data/board.json', import.meta.url), 'utf8'));
const table = await readFile(new URL('../data/specs.csv', import.meta.url), 'utf8');
const graph = boardGraph(json);
const specs = parseSpecs(table);
const statuses = (value, temperature) => reviewRail(graph, specs, 'VDD', value, temperature)
  .results.map(result => result.status);

test('voltage conversion is exact at millivolt resolution', () => {
  assert.equal(millivolts('1.7500', 'V'), 1750);
  assert.equal(millivolts('1750', 'mV'), 1750);
  assert.equal(millivolts('-0.025', 'V'), -25);
  for (const pair of [['1.7505', 'V'], ['', 'V'], ['NaN', 'V'], ['1e3', 'mV'], ['1', 'A']]) {
    assert.throws(() => millivolts(...pair));
  }
});

test('same voltage changes outcome with the applicable ambient interval', () => {
  assert.deepEqual(statuses(1750, 25), ['pass','pass','pass']);
  assert.deepEqual(statuses(1750, 70), ['pass','pass','pass']);
  assert.deepEqual(statuses(1750, 70.01), ['pass','fail','pass']);
  assert.deepEqual(statuses(1750, null), ['pass','unknown','pass']);
  assert.deepEqual(statuses(null, 25), ['unknown','unknown','unknown']);
  assert.deepEqual(statuses(1650, 25), ['fail','fail','pass']);
  assert.deepEqual(statuses(1890, 85), ['pass','pass','pass']);
});

test('input rail traces through the regulator but checks only its direct consumer', () => {
  const result = reviewRail(graph, specs, 'VIN', 5000, 25);
  assert.equal(result.results.length, 2);
  assert.match(result.results[1].label, /TPS7A20/);
  assert.deepEqual(impact(graph, 'VIN').get('U3'), ['VIN','U1','VDD','U3']);
  assert.match(result.results[1].evidence.url, /tps7a20/);
});

test('missing reviewed matches and malformed inputs are explicit', () => {
  assert.deepEqual(reviewRail(graph, new Map(), 'VDD', 1800, 25).results.map(x => x.status),
    ['pass','unknown','unknown']);
  assert.throws(() => parseSpecs(table.replace('1.6,6,V', '7,6,V')), /Invalid/);
  assert.throws(() => boardGraph({...json, edges: [{from:'VDD', to:'MISSING', port:'VCC'}]}), /Invalid/);
});

test('cyclic input still returns one path per downstream node', () => {
  const cycle = boardGraph({...json, edges: [...json.edges,{from:'U3',to:'VIN',port:'OUT'}]});
  assert.equal(impact(cycle, 'VIN').size, 4);
});
