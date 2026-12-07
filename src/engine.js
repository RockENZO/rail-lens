const fields = 'part,port,min,max,unit,tempMinC,tempMaxC,revision,locator,url';
const keyFor = (part, port) => JSON.stringify([part, port]);

export function millivolts(value, unit) {
  const input = String(value).trim();
  if (!/^-?\d+(?:\.\d+)?$/.test(input) || !['V', 'mV'].includes(unit)) {
    throw new Error('Enter a decimal voltage in V or mV.');
  }
  const [whole, fraction = ''] = input.split('.');
  const places = unit === 'V' ? 3 : 0;
  if (fraction.replace(/0+$/, '').length > places) {
    throw new Error('Voltage resolution is one millivolt.');
  }
  const magnitude = Number(whole.replace('-', '')) * 10 ** places
    + Number(fraction.slice(0, places).padEnd(places, '0'));
  if (!Number.isSafeInteger(magnitude)) throw new Error('Voltage is out of range.');
  return whole.startsWith('-') ? -magnitude : magnitude;
}

export function parseSpecs(text) {
  const [header, ...lines] = text.trim().split(/\r?\n/);
  if (header !== fields || !lines.length) throw new Error('Unexpected specification table format.');
  const specs = new Map();
  for (const line of lines) {
    const columns = line.split(',');
    if (columns.length !== 10) throw new Error('Malformed specification row.');
    const [part, port, min, max, unit, from, to, revision, locator, url] = columns;
    const minMv = millivolts(min, unit);
    const maxMv = millivolts(max, unit);
    const conditional = Boolean(from || to);
    const tempMin = Number(from);
    const tempMax = Number(to);
    if (!part || !port || !revision || !locator || !url.startsWith('https://www.ti.com/') ||
        minMv > maxMv ||
        (conditional && (!from || !to || !Number.isFinite(tempMin) || !Number.isFinite(tempMax) || tempMin > tempMax))) {
      throw new Error('Invalid specification bounds or source.');
    }
    const rule = { minMv, maxMv, conditional, tempMin, tempMax, revision, locator, url };
    const key = keyFor(part, port);
    if (!specs.has(key)) specs.set(key, []);
    specs.get(key).push(rule);
  }
  return specs;
}

export function boardGraph(board) {
  if (board.schemaVersion !== 1 || !Array.isArray(board.nodes) || !Array.isArray(board.edges)) {
    throw new Error('Unsupported board format.');
  }
  const nodes = new Map();
  const downstream = new Map();
  for (const node of board.nodes) {
    if (!node.id || !node.label || nodes.has(node.id) || !['rail', 'component'].includes(node.kind)) {
      throw new Error('Invalid or duplicate board node.');
    }
    if (node.kind === 'rail' && (
      ![node.minMv, node.nominalMv, node.maxMv].every(Number.isSafeInteger) ||
      node.minMv > node.nominalMv || node.nominalMv > node.maxMv
    )) throw new Error('Invalid rail design range.');
    if (node.kind === 'component' && !node.part) throw new Error('Missing part identifier.');
    nodes.set(node.id, node);
    downstream.set(node.id, []);
  }
  for (const edge of board.edges) {
    const from = nodes.get(edge.from);
    const to = nodes.get(edge.to);
    if (!from || !to || !edge.port || from.kind === to.kind ||
        downstream.get(edge.from).some(existing => existing.to === edge.to && existing.port === edge.port)) {
      throw new Error('Invalid or duplicate power edge.');
    }
    downstream.get(edge.from).push(edge);
  }
  return { nodes, downstream };
}

export function impact(graph, start) {
  if (!graph.nodes.has(start)) throw new Error('Unknown topology node.');
  const paths = new Map([[start, [start]]]);
  const queue = [start];
  for (let i = 0; i < queue.length; i += 1) {
    for (const {to} of graph.downstream.get(queue[i])) {
      if (!paths.has(to)) {
        paths.set(to, [...paths.get(queue[i]), to]);
        queue.push(to);
      }
    }
  }
  paths.delete(start);
  return paths;
}

function compare(label, reading, minMv, maxMv, evidence) {
  const status = reading == null ? 'unknown' : reading >= minMv && reading <= maxMv ? 'pass' : 'fail';
  return { label, status, reading, minMv, maxMv, evidence };
}

export function reviewRail(graph, specs, railId, reading, temperature) {
  const rail = graph.nodes.get(railId);
  if (rail?.kind !== 'rail') throw new Error('Choose a power rail.');
  if ((reading != null && !Number.isSafeInteger(reading)) ||
      (temperature != null && !Number.isFinite(temperature))) {
    throw new Error('Invalid measurement or temperature.');
  }
  const results = [compare('Board design window', reading, rail.minMv, rail.maxMv, {
    locator: `Board definition · ${railId}`, revision: 'Illustrative design'
  })];
  for (const {to, port} of graph.downstream.get(railId)) {
    const node = graph.nodes.get(to);
    const rules = specs.get(keyFor(node.part, port)) ?? [];
    const applicable = rules.filter(rule => !rule.conditional ||
      (temperature != null && temperature >= rule.tempMin && temperature <= rule.tempMax));
    const label = `${to} · ${node.part} · ${port}`;
    if (!applicable.length) {
      results.push({label, status:'unknown', reading, evidence:rules[0],
        reason:rules.length ? 'Ambient temperature is missing or outside the reviewed conditions.' : 'No reviewed specification matches this part and pin.'});
      continue;
    }
    // Overlapping rows describe alternatives valid at this temperature.
    const chosen = applicable.find(rule => reading != null &&
      reading >= rule.minMv && reading <= rule.maxMv) ?? applicable[0];
    results.push({...compare(label, reading, chosen.minMv, chosen.maxMv, chosen),
      alternatives: applicable.map(({minMv, maxMv}) => ({minMv, maxMv}))});
  }
  return {rail, temperature, results, downstream: [...impact(graph, railId).values()]};
}
