import type {Evidence,Intake} from './api';

export function NetView({intake,selected,select,id,evidence}:{
  intake:Intake; selected?:string; select:(ref:string)=>void; id:string; evidence?:Evidence
}) {
  const parts=intake.candidates.records.filter(row=>row.kind==='component');
  const nets=intake.nets!;
  const positions=new Map(parts.map((part,i)=>[part.id,30+48*i]));
  const rows=intake.pages[0].text.split('\n');
  const region=evidence?.region;
  const linked=region && rows.slice(Math.round(region.top*rows.length),Math.round(region.bottom*rows.length));
  const active=parts.find(p=>p.id===selected);
  const connections=nets.filter(n=>!active || n.terminals.some(p=>p.ref===selected));
  return <section className="net-view" aria-label="XML connectivity">
    <div className="toolbar"><strong>Connectivity · {nets.length} nets</strong>
      <a href={'/api/documents/'+id+'/source'}>Download original</a></div>
    <p>Logical view only. Lines show membership without direction. Confirm part values and power roles before approval.</p>
    <div className="net-map">
      <svg width="480" height={Math.max(parts.length,nets.length)*48+12} aria-label="Component and net incidence">
        {nets.map((net,i)=>net.terminals.map(pin=>
          <line key={pin.locator} x1="184" y1={positions.get(pin.ref)}
            x2="304" y2={30+48*i} stroke={pin.ref===selected?'#087362':'#99b4c3'}
            strokeWidth={pin.ref===selected?3:1}/>))}
        {parts.map((part,i)=><g key={part.id} role="button" tabIndex={0} aria-label={'Inspect '+part.id}
          aria-pressed={selected===part.id} onClick={()=>select(part.id)}
          onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(part.id);}}}>
          <rect x="4" y={12+48*i} rx="6" width="180" height="36" fill={selected===part.id?'#096856':'#23445a'}/>
          <text x="14" y={35+48*i} fill="white">{(part.id+' · '+part.part).slice(0,20)}</text>
        </g>)}
        {nets.map((net,i)=><g key={net.code}>
          <rect x="304" y={12+48*i} rx="6" width="170" height="36" fill={net.rail_id?'#ffe3a3':'#e1ebef'}/>
          <text x="314" y={35+48*i} fill="#173147">{net.name.slice(0,18)}</text>
        </g>)}
      </svg>
    </div>
    <small>SHA-256 · {intake.source.sha256}</small>
    <pre>{linked?.join('\n')}</pre>
    {connections.map(net=><div key={net.code}>
      <strong>{net.name} · {net.rail_id ? 'Power mapping '+net.rail_id : 'Connectivity only'}</strong>
      {net.terminals.map(pin=><p key={pin.locator}>{pin.ref}.{pin.number} · {pin.function||'?'} · {pin.role||'?'}
        <br/><small>{pin.locator}</small></p>)}
    </div>)}
  </section>;
}
