import { readFileSync } from 'node:fs';
import { impact, millivolts, reviewRail } from '../src/engine.js';
import { approvedSpecifications } from '../src/reviewed-inputs.js';

const request = JSON.parse(readFileSync(0, 'utf8'));
try {
  const { board, specifications, action, rail, measurement } = request;
  const nodes = new Map();
  for (const record of board.records) {
    if (record.kind === 'component') nodes.set(record.id, record);
    if (record.kind === 'rail') {
      const { voltage, unit, nominal } = record;
      const design = [voltage?.minimum, voltage?.maximum, nominal];
      const known = unit && design.every(value => value != null);
      nodes.set(record.id, {
        ...record,
        ...(known && {
          minMv: millivolts(design[0], unit),
          maxMv: millivolts(design[1], unit),
          nominalMv: millivolts(design[2], unit),
        }),
      });
    }
  }
  const downstream = new Map([...nodes.keys()].map(id => [id, []]));
  const reverse = new Map([...nodes.keys()].map(id => [id, []]));
  for (const edge of board.records.filter(record => record.kind === 'edge')) {
    downstream.get(edge.source).push({to: edge.target, port: edge.pin});
    reverse.get(edge.target).push({to: edge.source, port: edge.pin});
  }
  let outcome;
  if (action === 'trace_upstream' || action === 'trace_downstream') {
    const edges = action === 'trace_upstream' ? reverse : downstream;
    outcome = { paths: [...impact({nodes, downstream: edges}, rail).values()] };
  } else if (action === 'verify_voltage') {
    const reading = measurement?.voltage == null ? null : millivolts(measurement.voltage, measurement.unit);
    const index = approvedSpecifications(specifications);
    const graph = {nodes, downstream};
    outcome = reviewRail(graph, index, rail, reading, measurement?.ambient_c ?? null);
    // The graph can preserve reviewed topology even when its design limits are absent.
    if (nodes.get(rail).nominalMv == null) {
      outcome.results[0] = {
        ...outcome.results[0], status: 'unknown', reason: 'The reviewed rail has no complete design window.',
      };
    }
  } else {
    throw new Error('Unsupported engineering tool.');
  }
  console.log(JSON.stringify(outcome));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
