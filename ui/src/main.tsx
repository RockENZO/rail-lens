import {Live} from './live/Live';
import {Studio} from './Studio';
import {useEffect,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {api,message} from './api';
import type {Citation,ListRow,Mode} from './api';
import {Documents} from './Documents';
import {Copilot} from './Copilot';
import './style.css';

function App(){
  const [documents,setDocuments]=useState<ListRow[]>([]);
  const [mode,setMode]=useState<Mode>('offline');
  const [view,setView]=useState<'documents'|'board'|'visual'|'live'>(location.hash==='#live'?'live':location.hash==='#visual'?'visual':'documents');
  const [selected,setSelected]=useState('');
  const [citation,setCitation]=useState<Citation>();
  const [board,setBoard]=useState('');
  const [error,setError]=useState('');
  const working=documents.some(row=>row.status==='queued'||row.status==='running');

  const reload=async()=>setDocuments(await api<ListRow[]>('/documents'));
  useEffect(()=>{
    const controller=new AbortController();
    const update=()=>api<ListRow[]>('/documents',{signal:controller.signal}).then(setDocuments).catch(error=>{
      if(!controller.signal.aborted) setError(message(error));
    });
    void update();
    const timer=working ? window.setInterval(()=>void update(),900) : undefined;
    return ()=>{controller.abort();if(timer!==undefined)window.clearInterval(timer);};
  },[working]);

  return <main className={view==='visual'||view==='live'?'dark':''}>
    <header className="masthead">
      <div><p className="eyebrow">RAIL LENS</p><h1>Engineering workbench</h1>
        <p className="subtitle">Review source evidence, trace power dependencies, and verify bench readings.</p></div>
      <label>Processing mode<select value={mode} onChange={event=>setMode(event.target.value as Mode)}>
        <option value="offline">Offline demo</option><option value="ollama">Local Ollama</option>
      </select></label>
    </header>
    <nav className="tabs" aria-label="Workbench views">
      <button type="button" aria-pressed={view==='visual'} onClick={()=>setView('visual')}>Visual studio</button>
      <button type="button" aria-pressed={view==='documents'} onClick={()=>setView('documents')}>Sources</button>
      <button type="button" aria-pressed={view==='board'} onClick={()=>setView('board')}>Board & copilot</button>
      <button type="button" aria-pressed={view==='live'} onClick={()=>setView('live')}>Live Testing</button>
      <a href="https://github.com/RockENZO/rail-lens" className="repo">Project documentation ↗</a>
    </nav>
    <div hidden={view!=='visual'}><Studio docs={documents} reload={reload} mode={mode} open={()=>setView('documents')}/></div>
    {view==='live'&&<Live docs={documents} mode={mode} reload={reload} open={source=>{setSelected(source.document_id);setCitation(source);setView('documents')}}/>}
    {error && <p role="alert" className="error">{error}</p>}
    <div hidden={view!=='documents'}>
      <Documents documents={documents} mode={mode} selected={selected} citation={citation}
        reload={reload} select={id=>{setCitation(undefined);setSelected(id);}}/>
    </div>
    <div hidden={view!=='board'}>
      <Copilot documents={documents} mode={mode} boardId={board} selectBoard={setBoard}
        openEvidence={source=>{setSelected(source.document_id);setCitation(source);setView('documents');}}/>
    </div>
  </main>;
}
createRoot(document.getElementById('root')!).render(<App/>);
