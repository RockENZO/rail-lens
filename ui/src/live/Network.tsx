import type { Session } from './Live';
import type { Point } from './data';
export function Network({
  session,
  selected,
  onSelect,
  point,
}: {
  session: Session;
  selected: string;
  onSelect: (id: string) => void;
  point?: Point;
}) {
  const { rules, config } = session;
  const nearby = rules.edges.filter((e) => [e.source, e.target].includes(config.rail));
  const checks = rules.checks.flatMap((c, i) =>
    !selected || selected === config.rail || c.ref === selected
      ? [{ ...c, decision: point?.checks?.[i]?.[0] }]
      : [],
  );
  return (
    <div className="network">
      <h3>Approved · rev {rules.board_revision}</h3>
      {nearby.map((edge) => (
        <div className="strip" key={JSON.stringify(edge)}>
          <button onClick={() => onSelect(edge.source)} aria-pressed={edge.source === selected}>
            {edge.source}
          </button>
          <span>→ {edge.pin} →</span>
          <button onClick={() => onSelect(edge.target)} aria-pressed={edge.target === selected}>
            {edge.target}
          </button>
        </div>
      ))}
      {checks.map((check) => (
        <small key={JSON.stringify([check.ref, check.pin])}>
          {check.ref} · {check.part} · {check.pin} {check.number ? '#' + check.number : ''}　
          <b className={check.decision}>{check.decision}</b>
        </small>
      ))}
      {!checks.length && <small>No direct load check here. Voltage is scoped to {config.rail}.</small>}
      {!rules.design_window && <small>Board limits unknown</small>}
      {rules.links.map((link) =>
        selected === link.target ? (
          <figure key={link.region_id}>
            <img src={'/api/documents/' + link.document_id + '/pages/1'} alt={'Reviewed ' + link.target} />
            <i
              style={{
                left: link.region.left * 100 + '%',
                top: link.region.top * 100 + '%',
                width: (link.region.right - link.region.left) * 100 + '%',
                height: (link.region.bottom - link.region.top) * 100 + '%',
              }}
            />
          </figure>
        ) : null,
      )}
    </div>
  );
}
