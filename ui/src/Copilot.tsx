import {useEffect,useState} from 'react';
import type {FormEvent} from 'react';
import {api,message,post,upload} from './api';
import type {Citation,DocumentRow,ListRow,Measurement,Mode,Report,ToolAnswer} from './api';
import {Topology} from './Topology';

export function Copilot({documents,boardId,selectBoard,mode,openEvidence}:{
  documents:ListRow[]; boardId:string; selectBoard:(id:string)=>void; mode:Mode;
  openEvidence:(citation:Citation)=>void;
}) {
  const [board,setBoard]=useState<DocumentRow>();
  const [error,setError]=useState('');
  const active=documents.find(item=>item.id===boardId && item.board);
  useEffect(()=>{
    if(!active) return;
    const controller=new AbortController();
    api<DocumentRow>('/documents/'+active.id,{signal:controller.signal}).then(setBoard).catch(error=>{
      if(!controller.signal.aborted) setError(message(error));
    });
    return ()=>controller.abort();
  },[active?.id]);
  return <section className="panel">
    <div className="panel-heading"><div><h2>Board workbench</h2><p>Scope measurements and questions to a reviewed board.</p></div>
      <label>Approved board<select value={boardId} onChange={event=>selectBoard(event.target.value)}>
        <option value="">Choose a board</option>
        {documents.filter(row=>row.board).map(row=><option value={row.id} key={row.id}>{row.filename} · {row.revision}</option>)}
      </select></label></div>
    {error && <p className="error" role="alert">{error}</p>}
    {board?.id===boardId && board.packet ?
      <BoardTools key={boardId} board={board} mode={mode} openEvidence={openEvidence}/> :
      <div className="empty"><p>Approve a diagram in Sources to begin a board review.</p></div>}
  </section>;
}

function BoardTools({board,mode,openEvidence}:{
  board:DocumentRow;mode:Mode;openEvidence:(citation:Citation)=>void;
}) {
  const packet=board.packet!;
  const defaultRail=packet.records.find(row=>row.kind==='rail')!.id;
  const [node,setNode]=useState(defaultRail);
  const [sample,setSample]=useState('');
  const [measurements,setMeasurements]=useState<Measurement[]>([]);
  const [question,setQuestion]=useState('Does the selected voltage pass and what is downstream?');
  const [revision,setRevision]=useState('');
  const [part,setPart]=useState('');
  const [pin,setPin]=useState('');
  const [reportResult,setReport]=useState<{scope:string;value:Report}>();
  const [checkResult,setChecks]=useState<{scope:string;value:ToolAnswer}>();
  const [trace,setTrace]=useState<{
    paths:string[][];direction:'upstream'|'downstream';node?:string;scope?:string;
  }>({paths:[],direction:'downstream'});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const rail=packet.records.some(row=>row.id===node&&row.kind==='rail') ? node : '';
  const path='/boards/'+board.id+'/measurements';
  const scope = JSON.stringify([board.id, rail, sample, revision, part, pin, mode, question.trim()]);
  const report = reportResult?.scope===scope ? reportResult.value : undefined;
  const checks = checkResult?.scope===scope ? checkResult.value : undefined;
  const {direction}=trace;
  const paths=trace.scope ? (trace.scope===scope ? trace.paths : []) :
    (trace.node===node ? trace.paths : []);
  const selectedSample=measurements.find(row=>String(row.id)===sample);

  useEffect(()=>{
    const controller=new AbortController();
    api<Measurement[]>(path,{signal:controller.signal}).then(setMeasurements).catch(error=>{
      if(!controller.signal.aborted) setError(message(error));
    });
    return ()=>controller.abort();
  },[path]);

  async function handle(action:()=>Promise<void>) {
    setBusy(true);
    setError('');
    try { await action(); }
    catch(error) {setError(message(error));}
    finally {setBusy(false);}
  }

  function selectNode(id:string) {
    setNode(id);
    setSample('');
    setTrace({paths:[],direction:'downstream'});
    setReport(undefined);
    setChecks(undefined);
  }

  async function doTrace(direction:'upstream'|'downstream') {
    await handle(async()=>{
      const output=await api<{paths:string[][]}>('/boards/'+board.id+'/trace/'+encodeURIComponent(node)+'?direction='+direction);
      setTrace({paths:output.paths,direction,node});
    });
  }

  async function sendMeasurement(event:FormEvent<HTMLFormElement>,csv:boolean) {
    event.preventDefault();
    const form=event.currentTarget;
    const data=new FormData(form);
    await handle(async()=>{
      const saved=csv ? await upload<{ids:number[]}>(path+'/import',data) :
        await post<{ids:number[]}>(path,{rail,voltage:data.get('voltage')||null,
          unit:data.get('voltage')?data.get('unit'):null,ambient_c:data.get('ambient_c')||null,label:data.get('label')});
      const current=await api<Measurement[]>(path);
      setMeasurements(current);
      const first=current.find(row=>saved.ids.includes(row.id)&&row.rail===rail);
      if(first) setSample(String(first.id));
      form.reset();
    });
  }

  async function runTool(direct:boolean) {
    await handle(async()=>{
      const payload={board_id:board.id,rail,measurement_id:sample?Number(sample):null,part:part||null,
        pin:pin||null,revision:revision||null,mode,question:question.trim()||'Verify voltage.'};
      setReport(undefined);
      setChecks(undefined);
      if(direct) {
        setChecks({scope,value:await post<ToolAnswer>('/verify',payload)});
        return;
      }
      const result=await post<Report>('/ask',payload);
      setReport({scope,value:result});
      const pathStep=result.trace.find(step=>step.tool==='trace_downstream' && step.output) ??
        result.trace.find(step=>step.tool==='trace_upstream' && step.output);
      setTrace({
        paths:pathStep ? (pathStep.output as {paths:string[][]}).paths : [],
        direction:pathStep?.tool==='trace_upstream'?'upstream':'downstream',scope,
      });
    });
  }

  return <>
    <Topology logical={!!board.intake?.nets?.length} records={packet.records} active={node} affected={direction==='downstream'?[...new Set(paths.flatMap(path=>path.slice(1)))]:[]} select={selectNode}/>
    {!!board.intake?.nets?.length && node && <button onClick={()=>openEvidence({
      document_id:board.id, revision:packet.source.revision,
      ...packet.records.find(row=>row.id===node)!.evidence
    })}>View XML evidence · {node}</button>}
    <div className="toolbar">
      <button disabled={busy} type="button" onClick={()=>void doTrace('upstream')}>Trace upstream</button>
      <button disabled={busy} type="button" onClick={()=>void doTrace('downstream')}>Trace downstream</button>
    </div>
    {paths.length>0&&<p role="status">{direction==='downstream'?'Potential downstream paths':'Upstream paths'} · {paths.map(path=>path.join(' → ')).join(' / ')}</p>}
    <div className="lab-grid">
      <section className="subpanel">
        <h3>Bench measurements</h3>
        <form className="stack" onSubmit={event=>void sendMeasurement(event,true)}>
          <label>Measurement CSV<input type="file" name="file" accept=".csv,text/csv" required /></label>
          <button disabled={busy}>Import measurements</button>
        </form>
        <form className="stack measure" onSubmit={event=>void sendMeasurement(event,false)}>
          <label>Sample label<input name="label" required placeholder="Bench test label"/></label>
          <div className="triple">
            <label>Voltage<input name="voltage" inputMode="decimal" placeholder="Unknown"/></label>
            <label>Unit<select name="unit"><option>V</option><option>mV</option></select></label>
            <label>Ambient °C<input name="ambient_c" inputMode="decimal" placeholder="Unknown"/></label>
          </div>
          <button disabled={busy||!rail}>Save measurement</button>
        </form>
      </section>
      <section className="subpanel">
        <h3>Engineering copilot</h3>
        <form className="stack" onSubmit={event=>{event.preventDefault();void runTool(false);}}>
          <label>Active power rail<select value={rail} onChange={event=>selectNode(event.target.value)}>
            <option value="">Choose a rail</option>
            {packet.records.filter(record=>record.kind==='rail').map(rail=>
              <option key={rail.id} value={rail.id}>{rail.label}</option>)}
          </select></label>
          <label>Selected measurement<select value={sample} onChange={event=>setSample(event.target.value)}>
            <option value="">No measurement</option>
            {measurements.filter(row=>row.rail===rail).map(row=><option key={row.id} value={row.id}>
              {row.sample_label} · {row.voltage===null?'Unknown':row.voltage+' '+row.unit}
            </option>)}
          </select></label>
          <div className="triple">
            <label>Part<input value={part} onChange={event=>setPart(event.target.value)} placeholder="Optional" /></label>
            <label>Pin<input value={pin} onChange={event=>setPin(event.target.value)} placeholder="Optional" /></label>
            <label>Spec revision<input value={revision} onChange={event=>setRevision(event.target.value)} placeholder="Optional"/></label>
          </div>
          <label>Troubleshooting question<textarea rows={3} value={question} onChange={event=>setQuestion(event.target.value)} maxLength={500} required /></label>
          <div className="toolbar">
            <button className="primary" disabled={busy||!rail}>Ask copilot</button>
            <button disabled={busy||!rail} type="button" onClick={()=>void runTool(true)}>Verify voltage</button>
          </div>
        </form>
      </section>
    </div>
    {busy && <p role="status">Running workbench tools…</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {checks && <section aria-label="Voltage checks" className="result">
      <h3>Voltage checks</h3>
      <p>{selectedSample ? selectedSample.sample_label+' · '+(selectedSample.voltage===null ?
        'unknown voltage' : selectedSample.voltage+' '+selectedSample.unit) : 'No measurement selected'}</p>
      <ul>{checks.results.map(row=><li key={row.label}><span className={'pill '+row.status}>{row.status}</span> {row.label} {row.reason}</li>)}</ul>
    </section>}
    {report && <section aria-label="Grounded answer" className="result">
      <div className="panel-heading">
        <div><h3>Grounded answer</h3><p>Planning · {report.mode.planning} / Explanation · {report.mode.explanation}</p></div>
        <a className="button" href={'/api/reports/'+report.id} download>Download review report</a>
      </div>
      {report.warnings.map(warning=><p role="status" key={warning}>{warning}</p>)}
      <ul>{report.answer.map((row,index)=><li key={index}>{row.text}
        {row.citation && <button className="citation" type="button" onClick={()=>{
          if(row.citation)openEvidence(row.citation);
        }}>Evidence · {row.citation.revision} p. {row.citation.page}</button>}
      </li>)}</ul>
      <details aria-label="Execution trace"><summary>Execution trace</summary>
        {report.trace.map(row=><details key={row.tool}><summary>{row.tool} · {row.duration_ms} ms</summary>
          <pre>{JSON.stringify(row,null,2)}</pre></details>)}
      </details>
    </section>}
  </>;
}
