import { Network } from './Network';
import { Investigation } from './Investigation';
import { useEffect, useRef, useState } from 'react';
import {
  api,
  message,
  post,
  type ListRow,
  type Mode,
  type DocumentRow,
  type Citation,
  type Region,
} from '../api';
import { demo } from '../visual';
import { Ring, received, type Point } from './data';
import { Scope } from './Scope';
import './live.css';
type Summary = {
  id: string;
  config: { source: string; rail: string; board_id: string; freshness: number; rate: number; mode: Mode };
  status: string;
};
export type Session = Summary & {
  state: {
    status: string;
    cursor: number;
    seq: number;
    scenario: string;
    automatic: boolean;
    notes?: Note[];
    gaps: number;
    duplicates: number;
  };
  rules: {
    checks: { ref: string; part: string; pin: string; number?: string }[];
    links: { target: string; region: Region; document_id: string; region_id: string }[];
    design_window: boolean;
    board_revision: string;
    edges: { source: string; target: string; pin: string }[];
  };
};
export type Note = { id: string; text: string; added: string };
export type Entry = {
  kind: string;
  cursor: number;
  received: string;
  data: {
    rows?: Point[];
    action?: string;
    status?: string;
    reason?: string;
    tool?: string;
    text?: string;
    error?: string | null;
    missing?: number;
    duplicates?: number;
  };
};
const scenarios = [
  'normal',
  'droop',
  'drop',
  'spike',
  'intermittent',
  'heat',
  'correlated',
  'missing',
  'invalid',
  'disconnected',
  'delayed',
  'out_of_order',
];
export function Live({
  docs,
  mode,
  reload,
  open,
}: {
  docs: ListRow[];
  mode: Mode;
  reload: () => Promise<void>;
  open: (c: Citation) => void;
}) {
  const [sessions, list] = useState<Summary[]>([]),
    [id, select] = useState(localStorage.getItem('rail-live') || '');
  const [board, setBoard] = useState(''),
    [rails, setRails] = useState<string[]>([]),
    [rail, setRail] = useState(''),
    [revision, rev] = useState('');
  const [source, choose] = useState('synthetic'),
    [csv, file] = useState(''),
    [rate, hz] = useState(20),
    [seed, random] = useState(7),
    [nominal, setNominal] = useState(2),
    [hold, setHold] = useState(2),
    [margin, setMargin] = useState(15),
    [sourceId, rename] = useState('');
  const [error, fail] = useState(''),
    [busy, wait] = useState(false);
  async function refresh() {
    list(await api<Summary[]>('/sessions'));
  }
  useEffect(() => {
    refresh().catch((e) => fail(message(e)));
  }, []);
  useEffect(() => {
    let valid = true;
    if (board)
      api<DocumentRow>('/documents/' + board)
        .then((row) => {
          if (valid) {
            const values = row.packet!.records.filter((r) => r.kind === 'rail').map((r) => r.id);
            setRails(values);
            setRail(values[0]);
          }
        })
        .catch((e) => fail(message(e)));
    return () => {
      valid = false;
    };
  }, [board]);
  function change(v: string) {
    select(v);
    localStorage.setItem('rail-live', v);
  }
  async function create(example: boolean) {
    wait(true);
    fail('');
    try {
      const cfg = example
        ? { board_id: (await demo()).board_id, rail: 'VDD', revision: 'DEMO-A', source: 'synthetic' }
        : { board_id: board, rail, revision: revision || null, source, csv: source === 'csv' ? csv : null };
      const session = await post<Session>('/sessions', {
        ...cfg,
        source_id: (!example && sourceId.trim()) || cfg.source + '-01',
        nominal: example ? 2 : nominal,
        debounce: hold,
        hysteresis_mv: margin,
        mode,
        rate,
        seed,
      });
      change(session.id);
      await Promise.all([reload(), refresh()]);
    } catch (e) {
      fail(message(e));
    } finally {
      wait(false);
    }
  }
  return (
    <div className="live">
      <aside>
        <h2>Test bench</h2>
        <button className="primary" disabled={busy} onClick={() => create(true)}>
          Load live demo
        </button>
        <small>Intermittent power rail failure · synthetic board</small>
        <label>
          Test sessions
          <select value={id} onChange={(e) => change(e.target.value)}>
            <option value="">Select session</option>
            {sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.config.rail} · {s.config.source} · {s.id.slice(0, 6)}
              </option>
            ))}
          </select>
        </label>
        {id && (
          <>
            <small>Session · {id}</small>
            <div className="strip">
              <a download href={'/api/sessions/' + id + '/report?format=json'}>
                Export JSON
              </a>
              <a download href={'/api/sessions/' + id + '/report?format=html'}>
                Export HTML
              </a>
            </div>
          </>
        )}
        <details open={!id}>
          <summary>New acquisition</summary>
          <label>
            Reviewed board
            <select value={board} onChange={(e) => setBoard(e.target.value)}>
              <option value="">Select board</option>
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
            Power rail
            <select value={rail} onChange={(e) => setRail(e.target.value)}>
              {rails.map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
          </label>
          <label>
            Document revision
            <input value={revision} onChange={(e) => rev(e.target.value)} />
          </label>
          <label>
            Source
            <select value={source} onChange={(e) => choose(e.target.value)}>
              {['synthetic', 'manual', 'csv', 'mock', 'serial', 'scpi'].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            Source ID
            <input value={sourceId} placeholder={source + '-01'} onChange={(e) => rename(e.target.value)} />
          </label>
          {source === 'synthetic' && (
            <label>
              Baseline V
              <input
                type="number"
                step="any"
                min="0.001"
                value={nominal}
                onChange={(e) => setNominal(+e.target.value)}
              />
            </label>
          )}
          <label>
            Debounce frames
            <input
              type="number"
              min={1}
              max={100}
              value={hold}
              onChange={(e) => setHold(+e.target.value)}
            />
          </label>
          <label>
            Hysteresis mV
            <input
              type="number"
              min={0}
              max={1000}
              value={margin}
              onChange={(e) => setMargin(+e.target.value)}
            />
          </label>
          {source === 'csv' && (
            <input
              aria-label="Timed CSV"
              type="file"
              accept=".csv"
              onChange={async (e) => file((await e.target.files?.[0]?.text()) || '')}
            />
          )}
          <label>
            Frames / s<input type="number" value={rate} onChange={(e) => hz(+e.target.value)} />
          </label>
          <label>
            Seed
            <input type="number" value={seed} onChange={(e) => random(+e.target.value)} />
          </label>
          <button disabled={busy || !board || !rail} onClick={() => create(false)}>
            Create session
          </button>
        </details>
        {error && <p role="alert">{error}</p>}
      </aside>
      {id ? (
        <Run
          key={id}
          id={id}
          open={open}
          change={async (v) => {
            change(v);
            await refresh();
          }}
        />
      ) : (
        <section className="intro">
          <h2>Investigating an Intermittent Power Rail Failure</h2>
          <p>
            Load the sensor board to monitor VDD, current and ambient temperature. No instrument connection
            required.
          </p>
        </section>
      )}
    </div>
  );
}
function Run({
  id,
  change,
  open,
}: {
  id: string;
  change: (v: string) => void;
  open: (c: Citation) => void;
}) {
  const base = '/sessions/' + id;
  const [session, set] = useState<Session>(),
    [error, fail] = useState(''),
    [link, connect] = useState('Connecting');
  const [points, render] = useState<Point[]>([]),
    [events, timeline] = useState<Entry[]>([]),
    [frozen, freeze] = useState<Point[]>(),
    [fitted, fit] = useState(false);
  const [selected, pick] = useState<Point>(),
    [component, highlight] = useState(''),
    [fps, frequency] = useState(15);
  const [replay, play] = useState<{ after: number; until: number; speed: number }>(),
    [speed, multiply] = useState(2);
  const [historyCursor, setCursor] = useState('');
  const [clock, tick] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  const pending = useRef(Promise.resolve(true));
  const update = (next: Session) =>
    set((prev) => (prev && prev.state.cursor > next.state.cursor ? prev : next));
  const refresh = () => api<Session>(base).then(update);
  useEffect(() => {
    refresh().catch((e) => fail(message(e)));
  }, []);
  useEffect(() => {
    let closed = false,
      timer = 0,
      socket: WebSocket | undefined,
      after = replay?.after || 0,
      dirty = false;
    const buffer = new Ring<Point>(20000),
      log = new Ring<Entry>(120);
    function receive(e: Entry, live = true) {
      if (e.cursor <= after) return;
      if (after && e.cursor !== after + 1) fail('Timeline gap at ' + after);
      after = e.cursor;
      dirty = true;
      if (e.data.rows) for (const point of received(e.cursor, e.data.rows)) buffer.push(point);
      else {
        log.push(e);
        if (live && !replay && ['control', 'gap', 'note'].includes(e.kind))
          refresh().catch((e) => fail(message(e)));
      }
    }
    async function start() {
      try {
        if (!after && !replay) {
          const history = await api<Entry[]>(base + '/measurements?latest=true&limit=50');
          if (history.length && history[0].cursor > 1) {
            const earlier = await api<Entry[]>(
              base +
                '/measurements?latest=true&only=incident,review,investigation,instruction,gap,note&until=' +
                (history[0].cursor - 1),
            );
            earlier.forEach((e) => log.push(e));
          }
          if (closed) return;
          history.forEach((e) => receive(e, false));
        }
        if (closed) return;
        socket = new WebSocket(
          'ws://' +
            location.host +
            '/ws' +
            base +
            '?after=' +
            after +
            (replay ? '&until=' + replay.until + '&speed=' + replay.speed : ''),
        );
        socket.onopen = () => {
          connect(replay ? 'Replay' : 'Connected');
          if (!replay) refresh().catch((e) => fail(message(e)));
        };
        socket.onmessage = (m) => {
          const e = JSON.parse(m.data);
          if (e.kind) receive(e);
        };
        socket.onclose = () => {
          if (closed) return;
          if (replay && after === replay.until) {
            connect('Replay complete');
            return;
          }
          connect('Disconnected · retrying');
          timer = window.setTimeout(start, 1000);
        };
      } catch (e) {
        if (!closed) {
          fail(message(e));
          timer = window.setTimeout(start, 2000);
        }
      }
    }
    render([]);
    timeline([]);
    freeze(undefined);
    fit(false);
    pick(undefined);
    void start();
    const paint = window.setInterval(() => {
      if (dirty) {
        render(buffer.list());
        timeline(log.list().reverse());
        dirty = false;
      }
    }, 1000 / fps);
    return () => {
      closed = true;
      clearTimeout(timer);
      clearInterval(paint);
      socket?.close();
    };
  }, [replay, fps]);
  function act(action: string, args: object = {}) {
    return (pending.current = pending.current.then(async () => {
      fail('');
      try {
        if (action === 'replay') play(await post(base + '/replay', { speed, ...args }));
        else if (action === 'reset') change((await post<Session>(base + '/reset', {})).id);
        else if (action === 'measurements') {
          const latest = await api<Session>(base);
          const response = await post<{ duplicates: number }>(base + '/measurements', [
            { ...args, seq: latest.state.seq + 1 },
          ]);
          if (response.duplicates)
            fail('Another writer submitted this sequence. Check history before retrying.');
          await refresh();
        } else if (action === 'ask') {
          await post(base + '/ask', args);
          await refresh();
        } else update(await post<Session>(base + '/' + action, args));
        return true;
      } catch (e) {
        fail(message(e));
        return false;
      }
    }));
  }
  if (!session) return <p role="status">{error || 'Opening session…'}</p>;
  const { state, config, rules } = session;
  const shown = frozen || points,
    last = selected || shown.at(-1);
  const running = state.status === 'running';
  const stale =
    running &&
    !replay &&
    config.source !== 'csv' &&
    points.length > 0 &&
    clock - Date.parse(points.at(-1)!.time) > config.freshness * 1000;
  return (
    <>
      <section>
        <div className="strip">
          <b>
            {config.rail} / {config.source.toUpperCase()}
          </b>
          <span>
            {link} · {state.status}
          </span>
          <button
            disabled={!!replay || state.status === 'stopped'}
            onClick={() => act(running ? 'pause' : state.status === 'paused' ? 'resume' : 'start')}
          >
            {running
              ? 'Pause acquisition'
              : state.status === 'paused'
                ? 'Resume'
                : state.status === 'stopped'
                  ? 'Stopped'
                  : 'Start'}
          </button>
          <button
            disabled={!!replay || !['running', 'paused'].includes(state.status)}
            onClick={() => act('stop')}
          >
            Stop
          </button>
          <button disabled={!!replay} onClick={() => act('reset')}>
            Reset
          </button>
        </div>
        <div className="strip">
          {config.source === 'synthetic' && (
            <select
              disabled={!!replay}
              aria-label="Scenario"
              value={state.scenario}
              onChange={(e) => act('scenario', { scenario: e.target.value })}
            >
              {scenarios.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          )}
          {config.source === 'synthetic' && running && !replay && (
            <button
              onClick={() =>
                act('scenario', { scenario: state.scenario === 'normal' ? 'droop' : 'normal' })
              }
            >
              {state.scenario === 'normal' ? 'Trigger droop' : 'Recover'}
            </button>
          )}
          <button
            onClick={() => {
              if (frozen) {
                freeze(undefined);
                fit(false);
                pick(undefined);
              } else freeze(points);
            }}
          >
            {frozen ? 'Jump to latest' : 'Freeze view'}
          </button>
          <select aria-label="Rendering FPS" value={fps} onChange={(e) => frequency(+e.target.value)}>
            {[10, 15, 20, 30].map((n) => (
              <option value={n} key={n}>
                {n} FPS
              </option>
            ))}
          </select>
          <select aria-label="Replay speed" value={speed} onChange={(e) => multiply(+e.target.value)}>
            {[0.5, 1, 2, 5, 10].map((n) => (
              <option value={n} key={n}>
                {n}×
              </option>
            ))}
          </select>
          <button onClick={() => (replay ? play(undefined) : act('replay'))}>
            {replay ? 'Exit replay' : 'Replay'}
          </button>
        </div>
        {config.source === 'manual' && !replay && (
          <form
            className="strip"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              void act('measurements', {
                timestamp: new Date().toISOString(),
                voltage: Number(f.get('v')),
                current: Number(f.get('a')),
                temperature: f.get('c') ? Number(f.get('c')) : null,
              });
            }}
          >
            <input name="v" placeholder="V" type="number" step="any" required />
            <input name="a" placeholder="A" type="number" step="any" required />
            <input name="c" placeholder="°C" type="number" step="any" />
            <button disabled={!running}>Sample</button>
          </form>
        )}
        {error && <p role="alert">{error}</p>}
        {stale && <p role="alert">UNKNOWN · Source overdue. Values below are historical.</p>}
        <Scope
          held={!!frozen}
          fit={fitted}
          unfit={() => fit(false)}
          selected={component ? rules.checks.findIndex((c) => c.ref === component) : -1}
          rows={shown}
          rate={config.rate}
          freeze={() => freeze(shown)}
          pick={(p) => {
            pick(p);
            highlight(config.rail);
          }}
        />
        <div className="strip">
          <strong className={last?.status}>{last?.status || 'Waiting'}</strong>
          {last?.quality} · {component || config.rail} · {last?.mv ?? '—'} mV · {last?.c?.toFixed(2) ?? '—'}{' '}
          °C
        </div>
      </section>
      <aside>
        <Network session={session} selected={component} onSelect={highlight} point={last} />
        <small>
          {config.rate} frames/s ·{' '}
          {config.mode === 'offline' ? 'Deterministic mode' : 'Local Ollama requested'}
        </small>
        <Investigation
          session={session}
          events={events}
          act={act}
          open={open}
          replay={!!replay}
          inspect={async (issue) => {
            try {
              const window = await api<Entry[]>(
                base + '/measurements?after=' + Math.max(0, issue.cursor - 5) + '&limit=12',
              );
              const data = window.flatMap((e) => received(e.cursor, e.data.rows));
              freeze(data);
              fit(true);
              pick(data.find((p) => p.seq === issue.first));
              highlight(issue.component);
            } catch (e) {
              fail(message(e));
            }
          }}
        />
      </aside>
      <footer>
        <h3>
          Event timeline · {link} · {points.length} buffered · {state.gaps} missing · {state.duplicates}{' '}
          duplicate or late
        </h3>
        <form
          className="strip"
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              const page = await api<Entry[]>(
                base + '/measurements?only=samples&limit=12&after=' + (Number(historyCursor) - 1),
              );
              const data = page.flatMap((e) => received(e.cursor, e.data.rows));
              if (!data.length) {
                fail('No samples at or after this event.');
                return;
              }
              freeze(data);
              fit(true);
              pick(data[0]);
              fail('');
            } catch (e) {
              fail(message(e));
            }
          }}
        >
          <input
            type="number"
            aria-label="Event cursor"
            placeholder="Event #"
            min="1"
            required
            value={historyCursor}
            onChange={(e) => setCursor(e.target.value)}
          />
          <button disabled={!!replay}>Inspect history</button>
          <span>Recent events · UTC · Full timeline in export</span>
        </form>
        {points.length > 0 && (
          <div>
            #{points.at(-1)?.cursor}　{points.at(-1)?.time.slice(11, 23)}　{config.source} · sample #
            {points.at(-1)?.seq}　<b className={points.at(-1)?.status}>{points.at(-1)?.status}</b>　
            {points.at(-1)?.quality}
          </div>
        )}
        {events.map((e) => (
          <details key={e.cursor}>
            <summary>
              #{e.cursor}　{e.received.slice(11, 23)}　{e.kind}　
              {e.data.status ||
                e.data.action ||
                e.data.reason ||
                (e.data.tool && e.data.tool + (e.data.error ? ' · ' + e.data.error : '')) ||
                JSON.stringify(e.data)}
            </summary>
            <pre>{JSON.stringify(e.data, null, 2)}</pre>
          </details>
        ))}
      </footer>
    </>
  );
}
