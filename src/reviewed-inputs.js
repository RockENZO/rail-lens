import { boardGraph, millivolts } from './engine.js';

function requireApproval(packet) {
  if (packet?.schema_version !== 1 || !packet.source?.revision ||
      !packet.reviewer || !packet.reviewed_at || !Array.isArray(packet.records)) {
    throw new Error('Use an approved document export.');
  }
}

export function approvedSpecifications(packets) {
  const specs = new Map();
  const sourcesByKey = new Map();
  for (const packet of packets) {
    requireApproval(packet);
    const { source } = packet;
    for (const record of packet.records) {
      if (record.kind !== 'spec') continue;
      if (record.rating !== 'recommended' || !record.part || !record.pin ||
          !record.evidence?.region || record.uncertainties?.length ||
          !['ambient_temperature', 'unconditional'].includes(record.conditions)) {
        throw new Error('A specification is incomplete or has unsupported conditions.');
      }
      const conditional = record.conditions === 'ambient_temperature';
      const tempMin = Number(record.ambient_c?.minimum);
      const tempMax = Number(record.ambient_c?.maximum);
      if (conditional && (
        record.ambient_c?.minimum == null || record.ambient_c.maximum == null ||
        !Number.isFinite(tempMin) || !Number.isFinite(tempMax) || tempMin > tempMax
      )) throw new Error('A temperature interval is missing or invalid.');
      const url = new URL(source.public_url);
      if (url.protocol !== 'https:' || url.username || url.password) {
        throw new Error('Specification source must be a public HTTPS URL.');
      }
      url.hash = 'page=' + record.evidence.page;
      const key = JSON.stringify([record.part, record.pin]);
      // The verifier treats same-key rows as alternatives. Never combine unrelated revisions.
      if (sourcesByKey.has(key) && sourcesByKey.get(key) !== source.sha256) {
        throw new Error('Choose one reviewed source per part and pin.');
      }
      sourcesByKey.set(key, source.sha256);
      const minMv = millivolts(record.voltage.minimum, record.unit);
      const maxMv = millivolts(record.voltage.maximum, record.unit);
      if (minMv > maxMv) throw new Error('Invalid voltage interval.');
      if (!specs.has(key)) specs.set(key, []);
      specs.get(key).push({
        minMv, maxMv, conditional, tempMin, tempMax, url: url.href,
        revision: source.revision, locator: 'Page ' + record.evidence.page,
        region: record.evidence.region, sourceSha256: source.sha256, documentId: source.id,
      });
    }
  }
  return specs;
}

export function approvedBoard(packet) {
  requireApproval(packet);
  const nodes = [];
  const edges = [];
  for (const record of packet.records) {
    if (record.kind === 'edge') {
      edges.push({ from: record.source, to: record.target, port: record.pin });
    } else if (record.kind === 'component') {
      nodes.push({ kind: 'component', id: record.id, label: record.label, part: record.part });
    } else if (record.kind === 'rail') {
      const { voltage, nominal, unit } = record;
      if (voltage?.minimum == null || voltage.maximum == null || nominal == null || unit == null) {
        throw new Error('Rail ' + record.id + ' needs a reviewed design window and nominal voltage.');
      }
      nodes.push({
        kind: 'rail', id: record.id, label: record.label,
        minMv: millivolts(voltage.minimum, unit),
        maxMv: millivolts(voltage.maximum, unit),
        nominalMv: millivolts(nominal, unit),
      });
    }
  }
  if (!nodes.some(node => node.kind === 'rail')) throw new Error('No approved power rails.');
  return boardGraph({ schemaVersion: 1, nodes, edges });
}
