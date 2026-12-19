export type Mode = 'offline' | 'ollama';
export type Region = {left:number; top:number; right:number; bottom:number};
export type Evidence = {page:number; region:Region | null; excerpt?:string};
export type Candidate = {
  id:string; kind:'component'|'rail'|'edge'|'spec'; evidence:Evidence;
  part?:string; label?:string; pin?:string; source?:string; target?:string;
};
export type ListRow = {format?:string; source_revision?:string;
  id:string; filename:string; status:'queued'|'running'|'ready'|'failed';
  error:string|null; attempts:number; board:boolean; revision:string|null;
};
export type Intake = {
  nets?:Net[];
  source:{id:string; filename:string; revision:string|null; sha256:string};
  pages:{number:number; text:string}[];
  candidates:{records:Candidate[]; warnings:string[]};
  extractor:string;
};
export type Approval = {records:Candidate[]; reviewer:string; source:{revision:string}};
export type DocumentRow = ListRow & {packet:Approval|null; intake:Intake|null};
export type Measurement = {id:number; rail:string; voltage:string|null; unit:string|null;
  ambient_c:number|null; sample_label:string};
export type Citation = {document_id:string; page:number; region:Region|null; revision:string};
export type Report = {id:number; answer:{text:string; citation?:Citation|null}[];
  warnings:string[]; mode:{planning:string; explanation:string};
  trace:{tool:string; arguments:unknown; output:unknown; error:string|null; duration_ms:number; sources:unknown}[]};
export type ToolAnswer = {results:{label:string; status:string; reason?:string}[]};

export async function api<T>(path:string, options?:RequestInit):Promise<T> {
  const response = await fetch('/api' + path, options);
  const body = await response.json();
  if (!response.ok) {
    const detail = body.detail;
    throw new Error(typeof detail === 'string' ? detail :
      typeof detail?.error==='string' ? detail.error : Array.isArray(detail) ? detail.map(row => row.msg).join('; ') : 'Request failed.');
  }
  return body as T;
}

export function post<T>(path:string, payload:unknown):Promise<T> {
  return api<T>(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
}

export function upload<T>(path:string, data:FormData):Promise<T> {
  for (const [field,value] of data.entries()) {
    if (typeof value === 'string' && value.trim() === '') data.delete(field);
  }
  return api<T>(path,{method:'POST',body:data});
}

export function message(error:unknown) {
  return error instanceof Error ? error.message : 'Unexpected workbench error.';
}

export type Net = {
  code:string; name:string; rail_id:string|null;
  terminals:{ref:string; number:string; function:string|null; role:string|null; locator:string}[];
};
