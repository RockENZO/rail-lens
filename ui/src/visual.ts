import { api, post, upload } from './api';
import type { Region, DocumentRow, Measurement, Net, Citation, Report } from './api';

export type Box = {
  region_id: string;
  region: Region;
  label: string;
  candidates: string[];
  target: string | null;
  status: string;
  provenance: string;
  model: string;
  version: number;
};
export type Project = {
  entities: {
    id: string;
    kind: string;
    part?: string;
    bom?: { role: string };
    terminals: { number: string; function: string; net: string; rail: string | null }[];
    visual_regions: string[];
  }[];
  regions: Box[];
  measurements: Measurement[];
  nets: Net[];
  revision: string;
  edges: { source: string; target: string; pin: string }[];
  warnings: string[];
};
export type Result = {
  next_steps: string[];
  id: number;
  answer: string;
  refs: string[];
  paths: string[][];
  warnings: string[];
  trace: Report['trace'];
  results: { status: string; label: string; reason?: string }[];
  regions: Box[];
  sources: (Citation & { part: string; pin: string; excerpt: string; filename: string })[];
  hits: (Citation & { filename: string; body: string; score: number })[];
};
export async function sendFile(path: string, file: File, fields: Record<string, string> = {}) {
  const form = new FormData();
  form.append('file', file);
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  return upload<{ id: string; ids: number[] }>(path, form);
}
async function example(name: string) {
  const response = await fetch('/api/visual/demo/' + name);
  if (!response.ok) throw Error('Demo file unavailable');
  return new File([await response.blob()], name);
}
async function ingest(name: string, revision: string, review: boolean) {
  const { id } = await sendFile('/documents', await example(name), {
    reuse: 'true',
    revision,
    public_url: name === 'reference.png' ? 'https://www.ti.com/lit/ds/symlink/tmp116.pdf' : '',
  });
  for (let i = 0; i < 120; i++) {
    const row = await api<DocumentRow>('/documents/' + id);
    if (row.status === 'failed') throw Error(row.error || 'Intake failed');
    if (row.intake) {
      if (review && !row.packet)
        await post('/documents/' + id + '/review', {
          reviewer: 'Offline demo fixture',
          revision,
          records: row.intake.candidates.records,
        });
      return id;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw Error('Intake pending. Retry after it completes.');
}
export async function demo() {
  const board_id = await ingest('sensor.xml', 'A', true);
  const image_id = await ingest('sensor.png', 'A', false);
  await ingest('reference.png', 'DEMO-A', true);
  const scope = { board_id, image_id };
  await sendFile('/boards/' + board_id + '/bom', await example('sensor-bom.csv'));
  const existing = await api<Measurement[]>('/boards/' + board_id + '/measurements');
  if (!existing.some((m) => m.sample_label === 'A · Nominal'))
    await sendFile('/boards/' + board_id + '/measurements/import', await example('samples.csv'));
  await post('/visual/ground', { ...scope, provider: 'fixture' });
  return scope;
}
