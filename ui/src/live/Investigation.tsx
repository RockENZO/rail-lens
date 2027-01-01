import { useState } from 'react';
import type { Entry, Note, Session } from './Live';
import type { Citation } from '../api';
type Incident = {
  id: string;
  status: string;
  first: number;
  cursor: number;
  component: string;
  pin: string;
  min_mv: number;
  max_mv: number;
  spec: {
    source: { id: string; revision: string };
    evidence: { page: number; region: Citation['region'] };
  };
};
type Job = {
  question: string;
  version: number;
  status: string;
  provider: string;
  through: number;
  notes?: Note[];
  measurement_window?: { start: string; end: string };
  answers?: string[];
  observed_facts?: { min_mv: number; max_mv: number; fail: number; unknown: number };
  potentially_affected_nodes?: string[];
  hypotheses?: string[];
  missing_information?: unknown[];
  recommended_checks?: string[];
  prior_incidents?: number;
  supporting_evidence?: (Citation & { ref: string; pin: string; limits: number[] })[];
  trace?: { tool: string; duration_ms: number; error: string | null; selected_by?: string }[];
  comparisons?: object;
};
type Props = {
  session: Session;
  events: Entry[];
  act: (action: string, data: object) => Promise<boolean>;
  open: (c: Citation) => void;
  inspect: (i: Incident) => void;
  replay: boolean;
};
export function Investigation({ session, events, act, open, inspect, replay }: Props) {
  const [q, ask] = useState('Why did ' + session.config.rail + ' fail?');
  const [draft, write] = useState('');
  const [target, select] = useState('');
  const jobs = events.filter((e) => e.kind === 'investigation').map((e) => e.data as Job);
  const [view, show] = useState(0);
  const notes = session.state.notes || [];
  const running = jobs[0]?.status === 'running';
  const job = jobs.find((j) => j.version === view && j.status !== 'running') || jobs[0];
  const past = jobs.filter((j) => j.status !== 'running' && j.version !== jobs[0]?.version);
  const ids = new Set<string>();
  const incidents = events
    .filter((e) => ['incident', 'review'].includes(e.kind))
    .map((e) => e.data as Incident)
    .filter((e) => !ids.has(e.id) && ids.add(e.id));
  const issue = incidents.find((e) => e.id === target) || incidents[0];
  const decide = (action: string) =>
    act('decision', { action, incident_id: issue?.id, version: jobs[0]?.version });
  return (
    <>
      <h2>Investigation</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          show(0);
          act('ask', { question: q, incident_id: issue?.id });
        }}
      >
        <textarea aria-label="Live question" value={q} onChange={(e) => ask(e.target.value)} rows={2} />
        <div className="strip">
          <button disabled={replay || !q.trim()}>{running ? 'Redirect' : 'Ask'}</button>
          {running && (
            <button type="button" disabled={replay} onClick={() => decide('cancel')}>
              Cancel AI
            </button>
          )}
          <button
            type="button"
            disabled={replay}
            onClick={() => decide(session.state.automatic ? 'auto_off' : 'auto_on')}
          >
            {session.state.automatic ? 'Pause auto AI' : 'Resume auto AI'}
          </button>
        </div>
      </form>
      {!replay && (
        <details>
          <summary>Engineer notes · {notes.length}</summary>
          <small>Test context for later investigations. Notes never change a measured result.</small>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              // A rejected note stays in the box.
              if (await act('notes', { text: draft })) write((text) => (text === draft ? '' : text));
            }}
          >
            <textarea
              aria-label="Engineer note"
              placeholder="Load step to 200 mA at 10:42, bench supply B"
              maxLength={500}
              value={draft}
              onChange={(e) => write(e.target.value)}
              rows={2}
            />
            <button disabled={!draft.trim() || notes.length >= 10}>Add note</button>
          </form>
          {notes.map((n) => (
            <p key={n.id}>
              {n.text}{' '}
              <button
                type="button"
                aria-label={'Withdraw note ' + n.text}
                onClick={() => act('notes/' + n.id + '/withdraw', {})}
              >
                Withdraw
              </button>
            </p>
          ))}
        </details>
      )}
      {issue && (
        <>
          <h3>Incident · {issue.status}</h3>
          <select aria-label="Incident history" value={issue.id} onChange={(e) => select(e.target.value)}>
            {incidents.map((i) => (
              <option value={i.id} key={i.id}>
                {i.component} #{i.first} · {i.status}
              </option>
            ))}
          </select>
          <button onClick={() => inspect(issue)}>
            Inspect #{issue.first} · {issue.component} {issue.pin} · {issue.min_mv} mV
          </button>
          <div className="strip">
            {issue.status === 'OPEN' && (
              <button disabled={replay} onClick={() => decide('acknowledge')}>
                Acknowledge
              </button>
            )}
            {issue.status === 'RECOVERED' && (
              <button disabled={replay} onClick={() => decide('resolve')}>
                Resolve
              </button>
            )}
            <button
              disabled={replay}
              onClick={() => act('replay', { after: Math.max(0, issue.cursor - 10) })}
            >
              Replay incident
            </button>
            <button disabled={replay} onClick={() => decide('suspect')}>
              Suspect false positive
            </button>
            <button
              onClick={() =>
                open({
                  ...issue.spec.evidence,
                  document_id: issue.spec.source.id,
                  revision: issue.spec.source.revision,
                })
              }
            >
              Evidence · p.{issue.spec.evidence.page}
            </button>
          </div>
        </>
      )}
      {past.length > 0 && (
        <select aria-label="Investigation history" value={view} onChange={(e) => show(+e.target.value)}>
          <option value={0}>Latest analysis</option>
          {past.map((j) => (
            <option key={j.version} value={j.version}>
              v{j.version} · {j.status} · {j.question}
            </option>
          ))}
        </select>
      )}
      {job ? (
        <div aria-live="polite" className="finding">
          <strong>
            v{job.version} · {job.status}
          </strong>
          　#{job.through}
          <p>{job.question}</p>
          <small>{job.provider}</small>
          {job.measurement_window && (
            <small>
              {job.measurement_window.start?.slice(11, 23)} – {job.measurement_window.end?.slice(11, 23)}{' '}
              UTC
            </small>
          )}
          {job.notes?.map((n) => (
            <p key={n.id}>Engineer note, not measured · {n.text}</p>
          ))}
          {job.observed_facts && (
            <>
              {job.answers?.map((a) => (
                <p key={a}>{a}</p>
              ))}
              <h3>Observed</h3>
              {job.observed_facts.min_mv ?? '—'} – {job.observed_facts.max_mv ?? '—'} mV ·{' '}
              {job.observed_facts.fail} failed · {job.observed_facts.unknown} unknown
              <p>Earlier incidents in history · {job.prior_incidents}</p>
              <p>Potential impact · {job.potentially_affected_nodes?.join(' → ') || 'none traced'}</p>
              {job.supporting_evidence?.map((s, i) => (
                <button key={i} onClick={() => open(s)}>
                  {s.ref} {s.pin} · {s.limits.join('–')} mV · {s.revision} p.{s.page}
                </button>
              ))}
              {job.hypotheses?.map((h) => (
                <p key={h}>Hypothesis · {h}</p>
              ))}
              {job.missing_information?.map((m, i) => (
                <p key={i}>Missing · {typeof m === 'string' ? m : JSON.stringify(m)}</p>
              ))}
              {job.recommended_checks?.map((h) => (
                <p key={h}>Next · {h}</p>
              ))}
              {job.comparisons && Object.keys(job.comparisons).length > 0 && (
                <pre>{JSON.stringify(job.comparisons, null, 2)}</pre>
              )}
              <details>
                <summary>Tool results</summary>
                {job.trace?.map((t, i) => (
                  <details key={i}>
                    <summary>
                      {t.tool} · {t.duration_ms} ms{t.selected_by && ' · chosen by model'}
                      {t.error && ' · ' + t.error}
                    </summary>
                    <pre>{JSON.stringify(t, null, 2)}</pre>
                  </details>
                ))}
              </details>
            </>
          )}
        </div>
      ) : (
        <small>Waiting for a fault or a question.</small>
      )}
    </>
  );
}
