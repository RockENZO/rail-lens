import {NetView} from './NetView';
import {useEffect,useState} from 'react';
import type {FormEvent} from 'react';
import {api,message,post,upload} from './api';
import type {Candidate,Citation,DocumentRow,Evidence,ListRow,Mode} from './api';

type Props = {documents:ListRow[]; selected:string; citation?:Citation; mode:Mode; reload:()=>Promise<void>; select:(id:string)=>void};
export function Documents({documents,selected,citation,mode,reload,select}:Props) {
  const [document,setDocument] = useState<DocumentRow>();
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const status = documents.find(row => row.id === selected)?.status;

  useEffect(() => {
    if (!selected) return;
    const request = new AbortController();
    api<DocumentRow>('/documents/'+selected,{signal:request.signal}).then(setDocument).catch(error => {
      if (!request.signal.aborted) setError(message(error));
    });
    return () => request.abort();
  },[selected,status]);

  async function send(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError('');
    try {
      const data = new FormData(form);
      data.set('mode',mode);
      data.set('reuse','true');
      const result = await upload<{id:string}>('/documents',data);
      form.reset();
      await reload();
      select(result.id);
    } catch(error) {
      setError(message(error));
    } finally {
      setBusy(false);
    }
  }

  return <section className="workspace">
    <aside className="panel library">
      <h2>Source library</h2>
      <form className="stack" onSubmit={send}>
        <label>Document<input name="file" type="file" accept=".pdf,.png,.jpg,.jpeg,.xml" required /></label>
        <label>Public source URL<input name="public_url" type="url" placeholder="https://…" /></label>
        <div className="pair">
          <label>Revision<input name="revision" placeholder="Detect from PDF" /></label>
          <label>Focus page<input name="focus_page" type="number" min="1" max="100" placeholder="All" /></label>
        </div>
        <button className="primary" disabled={busy}>{busy?'Uploading…':'Upload source'}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      <nav aria-label="Uploaded documents" className="doc-list">
        {documents.map(row => <button key={row.id} type="button" className="doc-row"
          aria-pressed={row.id === selected} onClick={() => select(row.id)}>
          <span>{row.filename}</span><small>{row.revision ? 'Approved · '+row.revision : row.status}</small>
        </button>)}
      </nav>
    </aside>
    <section className="panel document">
      {document?.id === selected ? <DocumentDetails key={document.id+"-"+JSON.stringify(citation)} citation={citation} document={document}
        approved={next => {setDocument(next); void reload().catch(error => setError(message(error)));}} /> :
        <div className="empty"><h2>Review source evidence</h2><p>Upload a datasheet, KiCad XML or power diagram, or choose a source in the library.</p></div>}
    </section>
  </section>;
}

function EvidenceView({id,total,evidence,onPage,page}:{
  id:string; total:number; evidence?:Evidence; onPage:(page:number)=>void; page:number;
}) {
  const support = evidence?.page === page ? evidence.region : null;
  return <div>
    <div className="toolbar">
      <label>Source page <select value={page} onChange={event => onPage(Number(event.target.value))}>
        {Array.from({length:total},(_,i) => <option key={i+1}>{i+1}</option>)}
      </select></label>
      <a href={'/api/documents/'+id+'/source'}>Download original</a>
    </div>
    <div className="evidence">
      <img src={'/api/documents/'+id+'/pages/'+page} alt={'Original source, page '+page} />
      {support && <span aria-label="Evidence region" className="highlight" style={{
        left:100*support.left+'%',top:100*support.top+'%',
        width:100*(support.right-support.left)+'%',height:100*(support.bottom-support.top)+'%',
      }}/>}
    </div>
    {support && evidence?.excerpt && <p className="excerpt">{evidence.excerpt}</p>}
  </div>;
}

function DocumentDetails({document,citation,approved}:{document:DocumentRow; citation?:Citation; approved:(next:DocumentRow)=>void}) {
  if (!document.intake) return <div className="empty">
    <h2>{document.filename}</h2>
    <p role="status">{document.status === 'failed' ? document.error : 'Intake ' + document.status + '…'}</p>
  </div>;
  return <ReviewForm key={document.id+'-'+(document.packet ? 'approved' : 'pending')}
    document={document} citation={citation} approved={approved} />;
}

function ReviewForm({document,citation,approved}:{document:DocumentRow; citation?:Citation; approved:(next:DocumentRow)=>void}) {
  const intake = document.intake!;
  const records = document.packet?.records ?? intake.candidates.records;
  const [page,setPage] = useState(citation?.page ?? records[0]?.evidence.page ?? 1);
  const [selected,setSelected] = useState(citation ? undefined : records[0]?.id);
  const [text,setText] = useState(() => JSON.stringify(records,null,2));
  const [revision,setRevision] = useState(document.packet?.source.revision ?? intake.source.revision ?? '');
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const current = records.find(candidate => candidate.id === selected);
  async function review(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      const data = new FormData(event.currentTarget);
      const edited:Candidate[] = JSON.parse(text);
      if (!Array.isArray(edited)) throw new Error('Approved records must be a JSON array.');
      const packet = await post<DocumentRow['packet']>('/documents/'+document.id+'/review',
        {reviewer:data.get('reviewer'),revision,records:edited});
      approved({...document,packet});
    } catch(error) {
      setError(message(error));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <div className="panel-heading"><div><h2>{document.filename}</h2>
      <p>{intake.extractor} · {intake.pages.length} source pages</p></div>
      <span className="pill">{document.packet ? 'Approved' : 'Needs review'}</span></div>
    {(document.error || intake.candidates.warnings.length>0) && <details>
      <summary>Intake notices</summary>
      {[...new Set([document.error,...intake.candidates.warnings])].filter(Boolean).map(warning =>
        <p key={warning}>{warning}</p>)}
    </details>}
    <div className="review-grid">
      {intake.nets?.length ? <NetView intake={intake} id={document.id} selected={selected}
        select={setSelected} evidence={current?.evidence ?? citation}/> : <EvidenceView id={document.id} total={intake.pages.length} page={page} onPage={setPage} evidence={current?.evidence ?? citation} />}
      <div>
        <label>Evidence record<select value={selected||''} onChange={event => {
          const value = records.find(candidate => candidate.id===event.target.value);
          if (value) {setSelected(value.id);setPage(value.evidence.page);}
        }}>
          {!selected && <option value="">{citation ? 'Cited region' : 'No extraction candidates'}</option>}
          {records.map(row => <option key={row.id} value={row.id}>{row.kind} · {row.id}</option>)}
        </select></label>
        <form onSubmit={review} className="stack">
          <label>{document.packet ? 'Accepted records' : 'Review records (JSON)'}
            <textarea rows={13} spellCheck={false} value={text} onChange={event=>setText(event.target.value)}
              readOnly={!!document.packet || !!intake.nets?.length} /></label>
          {document.packet ? <p role="status">Approved by {document.packet.reviewer} · {revision}</p> :
            <>
              <div className="pair">
                <label>Reviewed revision<input value={revision} onChange={event=>setRevision(event.target.value)} required /></label>
                <label>Reviewer<input name="reviewer" required placeholder="Your name" /></label>
              </div>
              <button className="primary" disabled={busy}>{busy?'Saving…':'Approve reviewed records'}</button>
            </>}
          {error && <p role="alert" className="error">{error}</p>}
        </form>
      </div>
    </div>
  </>;
}
