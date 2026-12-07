import { readFileSync } from 'node:fs';
import { boardGraph, millivolts, reviewRail } from '../src/engine.js';
import { approvedBoard, approvedSpecifications } from '../src/reviewed-inputs.js';

const [specPath, rail, voltage, unit, ambient, boardPath] = process.argv.slice(2);
const read = path => JSON.parse(readFileSync(path, 'utf8'));
try {
  if (ambient == null || process.argv.length > 8) {
    throw new Error('Usage: node scripts/review-approved.mjs SPEC.json RAIL VOLTAGE V|mV TEMP_C|unknown [BOARD.json]');
  }
  if (ambient !== 'unknown' && !/^-?\d+(?:\.\d+)?$/.test(ambient)) {
    throw new Error('Enter a decimal ambient temperature or unknown.');
  }
  const graph = boardPath
    ? approvedBoard(read(boardPath))
    : boardGraph(read(new URL('../data/board.json', import.meta.url)));
  const specs = approvedSpecifications([read(specPath)]);
  const report = reviewRail(graph, specs, rail, millivolts(voltage, unit),
    ambient === 'unknown' ? null : Number(ambient));
  console.log(JSON.stringify(report, null, 2));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
