import { boardGraph, impact, millivolts, parseSpecs, reviewRail } from './engine.js';

const el = id => document.getElementById(id);
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function asset(name, format) {
  const response = await fetch(new URL(`../data/${name}`, import.meta.url));
  if (!response.ok) throw new Error(`Unable to load ${name}.`);
  return response[format]();
}

async function start() {
  const [board, table] = await Promise.all([asset('board.json', 'json'), asset('specs.csv', 'text')]);
  const graph = boardGraph(board);
  const specs = parseSpecs(table);
  const readings = new Map();
  const cards = new Map();
  const presets = {
    nominal: {vdd:'1800', temperature:'25'},
    cold: {vdd:'1750', temperature:'25'},
    hot: {vdd:'1750', temperature:'85'},
    missing: {vdd:'1750', temperature:''},
  };
  let active = 'VDD';
  let report;
  const diagram = el('diagram');
  const canvas = diagram.querySelector('canvas');
  const ctx = canvas.getContext('2d');

  function selectRail(id) {
    active = id;
    el('reading').value = readings.get(id)?.value ?? '';
    el('unit').value = readings.get(id)?.unit ?? 'mV';
    update();
  }

  for (const node of board.nodes) {
    const rail = node.kind === 'rail';
    const card = element(rail ? 'button' : 'div', '', `node ${node.kind}`);
    if (rail) {
      card.type = 'button';
      card.addEventListener('click', () => selectRail(node.id));
    }
    card.append(element('span', node.id, 'node-id'), element('strong', node.label),
      element('span', rail ? `${node.nominalMv} mV nominal` : node.part, 'node-detail'));
    card.dataset.node = node.id;
    cards.set(node.id, card);
    el('nodes').append(card);
  }

  function drawEdges() {
    const origin = diagram.getBoundingClientRect();
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(origin.width * scale);
    canvas.height = Math.round(origin.height * scale);
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    for (const {from, to} of board.edges) {
      const a = cards.get(from).getBoundingClientRect();
      const b = cards.get(to).getBoundingClientRect();
      const x = a.left + a.width / 2 - origin.left;
      const y = a.bottom - origin.top;
      const endX = b.left + b.width / 2 - origin.left;
      const endY = b.top - origin.top;
      const middle = (y + endY) / 2;
      ctx.strokeStyle = from === active ? '#8accc9' : '#485d68';
      ctx.lineWidth = from === active ? 2 : 1.5;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(x, middle);
      ctx.lineTo(endX, middle);
      ctx.lineTo(endX, endY);
      ctx.stroke();
    }
  }

  function update() {
    el('input-error').hidden = true;
    el('download').disabled = false;
    for (const [id, card] of cards) {
      if (graph.nodes.get(id).kind === 'rail') card.setAttribute('aria-pressed', id === active);
    }
    el('paths').replaceChildren(...[...impact(graph, active).values()]
      .map(path => element('li', path.join('  →  '))));
    drawEdges();
    const reading = el('reading').value.trim();
    const temperature = el('temperature').value.trim();
    try {
      const mv = reading ? millivolts(reading, el('unit').value) : null;
      if (temperature && !/^-?\d+(?:\.\d+)?$/.test(temperature)) throw new Error('Enter a decimal temperature in °C.');
      report = reviewRail(graph, specs, active, mv, temperature ? Number(temperature) : null);
    } catch (error) {
      el('input-error').textContent = error.message;
      el('input-error').hidden = false;
      el('download').disabled = true;
      el('checks').replaceChildren();
      el('summary').textContent = 'Enter a valid reading to run the checks.';
      report = undefined;
      return;
    }
    el('summary').textContent = `${active} · ${report.results.filter(check => check.status === 'fail').length} failed · ${report.results.filter(check => check.status === 'unknown').length} unknown`;
    el('checks').replaceChildren(...report.results.map(check => {
      const row = element('article', '', 'check');
      const title = element('div', '', 'check-title');
      title.append(element('strong', check.label), element('span', check.status, `badge ${check.status}`));
      const ranges = check.alternatives ?? [check];
      const allowed = [...new Set(ranges.map(row => `${row.minMv}–${row.maxMv}`))].join(' or ');
      const comparison = check.reason ?? `${check.reading == null ? 'No measurement' : `${check.reading} mV`} · ${allowed} mV allowed`;
      row.append(title, element('p', comparison));
      if (check.evidence) {
        const evidence = element(check.evidence.url ? 'a' : 'span',
          `${check.evidence.revision} · ${check.evidence.locator}`, 'evidence');
        if (check.evidence.url) evidence.href = check.evidence.url;
        row.append(evidence);
        if (check.evidence.conditional && check.status !== 'unknown') {
          row.append(element('p', `Cited row applies from ${check.evidence.tempMin} to ${check.evidence.tempMax} °C.`));
        }
      }
      return row;
    }));
  }

  function applyPreset() {
    const preset = presets[el('preset').value];
    readings.set('VIN', {value:'5000', unit:'mV'});
    readings.set('VDD', {value:preset.vdd, unit:'mV'});
    el('temperature').value = preset.temperature;
    selectRail('VDD');
  }

  el('preset').addEventListener('change', applyPreset);
  for (const id of ['reading', 'unit', 'temperature']) {
    el(id).addEventListener('input', () => {
      el('preset').value = 'custom';
      readings.set(active, {value:el('reading').value, unit:el('unit').value});
      update();
    });
  }
  el('download').addEventListener('click', () => {
    if (!report) return;
    const payload = {schemaVersion:1, board:board.name, source:board.source, inputMode:el('preset').value, ...report};
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2) + '\n'], {type:'application/json'}));
    const link = element('a');
    link.href = url;
    link.download = `rail-lens-${active.toLowerCase()}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  });
  el('workspace').hidden = false;
  new ResizeObserver(drawEdges).observe(diagram);
  applyPreset();
}

start().catch(error => {
  el('load-error').textContent = error.message;
  el('load-error').hidden = false;
});
