import { useState, useEffect } from 'react';
import { api, post, message } from './api';
import type { Citation, ListRow, Mode, Region } from './api';
import { demo, sendFile } from './visual';
import type { Box, Project, Result } from './visual';
import { Canvas } from './Canvas';
import './studio.css';

type Props = { docs: ListRow[]; reload: () => Promise<void>; mode: Mode; open: () => void };
export function Studio({ docs, reload, mode, open }: Props) {
  const [board, setBoard] = useState(''),
    [image, setImage] = useState('');
  const [state, setState] = useState<Project>(),
    [result, report] = useState<Result>();
  const [rail, setRail] = useState(''),
    [sample, setSample] = useState(0),
    [revision, setRevision] = useState('');
  const [selected, select] = useState(''),
    [active, activate] = useState<Box>(),
    [draft, draw] = useState<Region>();
  const [target, assign] = useState(''),
    [reviewer, sign] = useState('Local reviewer');
  const [citation, cite] = useState<Citation>(),
    [filter, filterBy] = useState('pending');
  const [question, ask] = useState('Which components are outside their voltage ranges?');
  const [provider, provide] = useState('ocr'),
    [query, search] = useState('all');
  const [error, fail] = useState(''),
    [busy, working] = useState(false),
    [execution, setExecution] = useState('');
  const scope = { board_id: board, image_id: image };
  const regions = state?.regions || [],
    entities = state?.entities || [];
  const entity = entities.find((e) => e.id === selected);
  type Evidence = {
    document_id: string;
    source: { revision: string; filename: string };
    body: { pin: string; evidence: { page: number; region: Region } };
  };
  const [specs, setSpecs] = useState<Evidence[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    setSpecs([]);
    if (entity?.part) {
      const params = new URLSearchParams({ part: entity.part });
      if (revision) params.set('revision', revision);
      api<Evidence[]>('/specifications?' + params, { signal: controller.signal })
        .then((rows) => {
          if (!controller.signal.aborted) setSpecs(rows);
        })
        .catch((error) => {
          if (!controller.signal.aborted) fail(message(error));
        });
    }
    return () => controller.abort();
  }, [entity?.part, revision]);
  const samples = state?.measurements.filter((m) => m.rail === rail) || [];
  const reading = samples.find((m) => m.id === sample);
  const pending = regions.filter((r) => r.status === 'pending');
  function reset() {
    report(undefined);
    cite(undefined);
  }
  function choose(r?: Box) {
    activate(r);
    select(r?.target || '');
    assign(r?.target || (r?.provenance === 'reference' ? r.candidates[0] : '') || '');
    draw(undefined);
    cite(undefined);
  }
  function inspect(id: string) {
    choose(regions.find((r) => r.target === id));
    select(id);
    assign(id);
  }
  async function run(action: () => Promise<void>) {
    working(true);
    fail('');
    try {
      await action();
    } catch (e) {
      fail(message(e));
    } finally {
      working(false);
      setExecution('');
    }
  }
  async function load(ids = scope, example = false) {
    const data = await post<Project>('/visual/project', ids);
    setState(data);
    setBoard(ids.board_id);
    setImage(ids.image_id);
    reset();
    const line = data.entities.find((e) => e.kind === 'rail')?.id || '';
    setRail(line);
    setSample(data.measurements.filter((m) => m.rail === line).at(-1)?.id || 0);
    setRevision(example ? 'DEMO-A' : '');
    if (!example) provide('ocr');
    choose(data.regions.find((r) => r.status === 'pending'));
  }
  async function save(reject = false) {
    const updates = await post<Box[]>('/visual/review', {
      ...scope,
      region_id: active?.region_id,
      version: active?.version || 0,
      reviewer,
      target: reject ? null : target,
      region: draft || active?.region,
    });
    setState(await post<Project>('/visual/project', scope));
    reset();
    choose(updates.find((r) => r.status === 'pending') || updates.find((r) => r.target === target));
  }
  async function submit() {
    const id = crypto.randomUUID();
    setExecution(id);
    reset();
    const out = await post<Result>('/visual/ask', {
      ...scope,
      rail,
      selected: selected || null,
      measurement_id: sample || null,
      revision: revision || null,
      mode,
      question,
      execution: id,
    });
    report(out);
    if (out.refs.length) inspect(out.refs[0]);
    else choose();
  }
  function changeSource() {
    setState(undefined);
    choose();
    reset();
    fail('');
  }
  const file = (path: string, label: string) => (
    <label>
      {label}
      <input
        type="file"
        accept=".csv"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = '';
          if (f)
            void run(async () => {
              await sendFile('/boards/' + board + path, f);
              setState(await post<Project>('/visual/project', scope));
              reset();
            });
        }}
      />
    </label>
  );
  return (
    <div className="studio" aria-busy={busy}>
      <aside className="explorer">
        <h2>Project explorer</h2>
        <button
          className="accent"
          disabled={busy}
          onClick={() =>
            run(async () => {
              const ids = await demo();
              await reload();
              await load(ids, true);
              provide('fixture');
            })
          }
        >
          Load sensor demo
        </button>
        <small>Reviewed fixtures · offline transcription</small>
        <label>
          Board
          <select
            value={board}
            onChange={(e) => {
              changeSource();
              setBoard(e.target.value);
            }}
          >
            <option value="">Reviewed netlist</option>
            {docs
              .filter((d) => d.board)
              .map((d) => (
                <option key={d.id} value={d.id}>
                  {d.filename} · {d.revision}
                </option>
              ))}
          </select>
        </label>
        <label>
          Drawing
          <select
            value={image}
            onChange={(e) => {
              changeSource();
              setImage(e.target.value);
            }}
          >
            <option value="">Select image</option>
            {docs
              .filter((d) => d.format === 'image' && d.source_revision !== 'DEMO-A')
              .map((d) => (
                <option key={d.id} value={d.id}>
                  {d.filename} · {d.revision || d.source_revision}
                </option>
              ))}
          </select>
        </label>
        <div className="row">
          <button disabled={!image || !board || busy} onClick={() => run(() => load())}>
            Open pair
          </button>
          <button onClick={open}>+ Sources</button>
        </div>
        <details>
          <summary>Sources · {docs.length}</summary>
          {docs.map((d) => (
            <small key={d.id}>
              {d.filename} · {d.revision || d.source_revision || d.status}
            </small>
          ))}
        </details>
        {state && (
          <>
            <h3>Components · {state.revision}</h3>
            {entities
              .filter((e) => e.kind === 'component')
              .map((e) => (
                <button
                  className="item"
                  key={e.id}
                  aria-pressed={e.id === selected}
                  onClick={() => inspect(e.id)}
                >
                  {e.id}　{e.part}
                  <small>
                    {e.bom?.role} · {e.visual_regions.length}{' '}
                    {e.visual_regions.length === 1 ? 'link' : 'links'}
                  </small>
                </button>
              ))}
            <h3>Power & measurements</h3>
            <label>
              Active rail
              <select
                value={rail}
                onChange={(e) => {
                  setRail(e.target.value);
                  setSample(0);
                  reset();
                  inspect(e.target.value);
                }}
              >
                {entities
                  .filter((e) => e.kind === 'rail')
                  .map((e) => (
                    <option key={e.id}>{e.id}</option>
                  ))}
              </select>
            </label>
            <label>
              Bench sample
              <select
                value={sample}
                onChange={(e) => {
                  setSample(+e.target.value);
                  reset();
                }}
              >
                <option value={0}>No reading</option>
                {samples
                  .slice()
                  .reverse()
                  .map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.sample_label}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Spec revision
              <input
                list="revisions"
                value={revision}
                placeholder="All reviewed"
                onChange={(e) => {
                  setRevision(e.target.value);
                  reset();
                }}
              />
            </label>
            <datalist id="revisions">
              {docs
                .filter((d) => d.revision && !d.board)
                .map((d) => (
                  <option key={d.id} value={d.revision!}>
                    {d.filename}
                  </option>
                ))}
            </datalist>
            <details>
              <summary>Import CSV</summary>
              {file('/bom', 'BOM CSV')}
              {file('/measurements/import', 'Readings CSV')}
            </details>
          </>
        )}
      </aside>
      <section className="middle">
        <div className="bar">
          <select
            aria-label="Grounding provider"
            value={provider}
            onChange={(e) => provide(e.target.value)}
          >
            <option value="fixture">Sensor fixture</option>
            <option value="ocr">Tesseract OCR</option>
            <option value="ollama">Ollama vision</option>
            <option value="vlx">VLX 1.5 · experimental</option>
          </select>
          <input aria-label="Visual target" value={query} onChange={(e) => search(e.target.value)} />
          <button
            disabled={!state || busy}
            onClick={() =>
              run(async () => {
                const res = await post<{ count: number; regions: Box[] }>('/visual/ground', {
                  ...scope,
                  provider,
                  query,
                  candidate_boxes: draft
                    ? [draft]
                    : provider === 'vlx'
                      ? regions
                          .filter((r) => r.status !== 'rejected')
                          .slice(0, 100)
                          .map((r) => r.region)
                      : [],
                });
                setState({ ...state!, regions: res.regions });
                reset();
                choose(res.regions.find((r) => r.status === 'pending'));
                if (!res.count) fail('No targets returned. Existing reviews preserved.');
              })
            }
          >
            Locate
          </button>
        </div>
        <Canvas
          key={image + (citation?.document_id || '') + citation?.page}
          image={state ? image : ''}
          boxes={regions}
          selected={active?.region_id || ''}
          highlights={result?.regions.map((r) => r.region_id) || []}
          citation={citation}
          choose={choose}
          draw={draw}
          back={() => cite(undefined)}
          annotation={
            reading
              ? rail +
                ' · ' +
                (reading.voltage ? reading.voltage + ' ' + reading.unit : 'No voltage') +
                ' · ' +
                (reading.ambient_c ?? '?') +
                ' °C'
              : ''
          }
        />
        {state && (
          <div className="paths">
            <h3>Reviewed power dependencies</h3>
            {state.edges.map((e) => (
              <button key={[e.source, e.pin, e.target].join(':')} onClick={() => inspect(e.target)}>
                {e.source} → {e.target} <small>{e.pin}</small>
              </button>
            ))}
            {result?.paths.map((p, i) => (
              <p key={i}>Potential path　{p.join(' → ')}</p>
            ))}
          </div>
        )}
      </section>
      <aside className="assistant">
        <h2>Engineering copilot</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void run(submit);
          }}
        >
          <textarea
            aria-label="Engineering question"
            rows={3}
            value={question}
            onChange={(e) => {
              ask(e.target.value);
              reset();
            }}
          />
          <div className="row">
            <button className="accent" disabled={!state || busy}>
              Run analysis
            </button>
            {execution && (
              <button type="button" onClick={() => post('/visual/cancel/' + execution, {})}>
                Cancel
              </button>
            )}
            {result && <a href={'/api/reports/' + result.id}>Export JSON ↓</a>}
          </div>
        </form>
        {busy && <p role="status">Processing…</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {result && (
          <div className="answer" aria-live="polite">
            {result.answer}
            {result.next_steps.map((step) => (
              <small key={step}>{step}</small>
            ))}
            {result.warnings.map((w, i) => (
              <p key={i}>{w}</p>
            ))}
            {result.sources.map((s, i) => (
              <button className="source" key={i} onClick={() => cite(s)}>
                ↗ {s.part} {s.pin} · {s.revision} p.{s.page}
                <small>{s.excerpt}</small>
              </button>
            ))}
            {result.sources.some((s) => s.revision === 'DEMO-A') && (
              <a
                href="https://www.ti.com/lit/ds/symlink/tmp116.pdf#page=4"
                target="_blank"
                rel="noreferrer"
              >
                Manufacturer PDF · p.4 ↗
              </a>
            )}
            {result.hits.length > 0 && (
              <details>
                <summary>Retrieved context</summary>
                {result.hits.map((h, i) => (
                  <button className="source" key={i} onClick={() => cite(h)}>
                    {h.filename} · p.{h.page} · {h.score.toFixed(4)}
                    <small>{h.body.slice(0, 140)}</small>
                  </button>
                ))}
              </details>
            )}
          </div>
        )}
        <h3>Inspector</h3>
        {entity ? (
          <>
            <strong>
              {entity.id}　{entity.part || entity.kind}
            </strong>
            {entity.terminals.map((p) => (
              <p key={p.number}>
                Pin {p.number} · {p.function} → {p.net}
              </p>
            ))}
            {specs.map((s, i) => (
              <button
                className="source"
                key={i}
                onClick={() =>
                  cite({ document_id: s.document_id, revision: s.source.revision, ...s.body.evidence })
                }
              >
                Inspect {s.source.filename} · {s.body.pin} p.{s.body.evidence.page}
              </button>
            ))}
            {state?.measurements
              .filter(
                (m) =>
                  m.rail === selected ||
                  entity.terminals.some((p) => p.rail === m.rail) ||
                  state.edges.some((e) => e.source === m.rail && e.target === entity.id),
              )
              .slice(0, 3)
              .map((m) => (
                <small key={m.id}>
                  {m.rail} · {m.voltage ?? '—'} {m.unit} · {m.ambient_c ?? '?'} °C
                </small>
              ))}
          </>
        ) : (
          <small>Select a region or component.</small>
        )}
        {state && (
          <>
            <h3>Link review</h3>
            {active && (
              <p>
                {active.label} · {active.status}
                <small>
                  {active.model} / {active.provenance} · {active.candidates.join(', ') || 'no match'}
                </small>
              </p>
            )}
            <button onClick={() => choose()}>New region</button>
            {draft && <p>New bounds ready · save to apply</p>}
            <label>
              Link to
              <select value={target} onChange={(e) => assign(e.target.value)}>
                <option value="">Choose entity</option>
                {entities.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.id} {e.part}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Reviewed by
              <input value={reviewer} onChange={(e) => sign(e.target.value)} />
            </label>
            <div className="row">
              <button disabled={busy || !target || !(draft || active)} onClick={() => run(() => save())}>
                Confirm link
              </button>
              <button disabled={busy || !active} onClick={() => run(() => save(true))}>
                Reject
              </button>
            </div>
          </>
        )}
      </aside>
      <footer>
        <div>
          <h3>Verification</h3>
          {result?.results.map((r, i) => (
            <p key={i}>
              <b className={r.status}>{r.status.toUpperCase()}</b> {r.label}
              <small>{r.reason}</small>
            </p>
          ))}
          {!result?.results.length && <small>No checks run</small>}
        </div>
        <div>
          <h3>Review queue · {pending.length}</h3>
          <select aria-label="Review filter" value={filter} onChange={(e) => filterBy(e.target.value)}>
            {['pending', 'confirmed', 'rejected'].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          {regions
            .filter((r) => r.status === filter)
            .map((r) => (
              <button key={r.region_id} onClick={() => choose(r)}>
                {r.label} · {r.provenance}
              </button>
            ))}
          {provider !== 'fixture' && state?.warnings.map((w, i) => <small key={i}>{w}</small>)}
        </div>
        <div>
          <h3>Execution trace</h3>
          {result?.trace.map((t) => (
            <details key={t.tool}>
              <summary>
                {t.tool} · {t.duration_ms} ms
              </summary>
              <pre>{JSON.stringify(t, null, 2)}</pre>
            </details>
          ))}
        </div>
      </footer>
    </div>
  );
}
