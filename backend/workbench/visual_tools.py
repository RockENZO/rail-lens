"""Bounded, deterministic routing over reviewed data. No document text enters the router."""
import re
from graphlib import TopologicalSorter, CycleError
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
import psycopg

from ..schemas import Identifier, Model
from .contracts import Question
from .copilot import engine, verify_resolved, supply_index
from .entities import Scope, project
from .grounding import matches


class VisualQuestion(Question, Scope):
    execution: UUID
    selected: Identifier | None = None


class Call(Model):
    tool: Literal['resolve_entity','trace_power_dependencies','get_measurements','retrieve_datasheet',
                  'lookup_operating_conditions','verify_voltage','highlight_region','highlight_power_path',
                  'get_connected_nets','get_component_pins','find_component']
    refs: tuple[Identifier,...] = ()
    rail: Identifier | None = None
    direction: Literal['upstream','downstream'] | None = None
    revision: str | None = None
    measurement_id: int | None = None
    query: str | None = None


class Session:
    def __init__(self, cancel):
        self.cancel = cancel
        self.start = monotonic()
        self.log = []
        self.seen = set()

    def check(self):
        if self.cancel.is_set():
            raise HTTPException(409,'Execution cancelled.')
        if monotonic()-self.start>25:
            raise HTTPException(504,'Execution deadline reached. Review manually.')

    def run(self, tool, action, **args):
        call = Call(tool=tool,**args)
        self.check()
        if len(self.log)>=12 or call in self.seen:
            raise HTTPException(409,'Repeated call or tool budget exceeded. Review manually.')
        self.seen.add(call)
        start = monotonic()
        for attempt in range(3):
            try:
                result = action()
                break
            except psycopg.OperationalError:
                if attempt==2:
                    raise HTTPException(503,dict(tool=tool,error='Database unavailable. Retry manually.'))
                self.cancel.wait(.1*2**attempt)
                self.check()
            except ValueError as error:
                raise HTTPException(422,dict(tool=tool,error=str(error)[:200])) from error
        self.check()
        self.log.append(dict(tool=tool,arguments=call.model_dump(exclude={'tool'},exclude_none=True),
                             duration_ms=round((monotonic()-start)*1000,2),output=result,error=None,retries=attempt))
        return result


def cycle(edges):
    graph = TopologicalSorter()
    for edge in edges:
        graph.add(edge['target'],edge['source'])
    try:
        graph.prepare()
    except CycleError as error:
        return error.args[1]
    return []


def intent(q,index,rail,selected):
    text=q.casefold()
    named=[ref for ref in index if matches(q,ref) or matches(q,index[ref].get('part') or ref)
           or matches(q,index[ref].get('label') or ref)]
    unknown=[s for s in re.findall(r'\b(?:[urcjql]|ic)\d+\b',text)
             if s not in {r.casefold() for r in index}]
    if unknown:
        return 'missing',[]
    if 'regulator' in text:
        return 'regulators',[r for r,v in index.items() if (v.get('bom') or {}).get('role')=='regulator']
    if re.search(r'upstream|downstream|affected|loses? power|power path|dependen',text):
        return ('upstream' if 'upstream' in text else 'downstream'), named or [selected or rail]
    if re.search(r'connected|connections|\bpins?\b|\bnets?\b',text):
        if not named and re.search(r'\d+(?:\.\d+)?\s*v\b',text):
            return 'missing',[]
        return 'connected',named or [selected or rail]
    if re.search(r'outside|fail|voltage|verify|check|range|pass|temperature|droop|why .*sensor',text):
        return 'verify', named
    if re.search(r'specification|datasheet|limit',text):
        return 'evidence', named or [selected or rail]
    if named and re.search(r'find|show|highlight|locate|where|select',text):
        return 'locate',named
    return 'unsupported',[]


def workflow(store, board, request, sample, cancel):
    session=Session(cancel)
    run=session.run
    rail=request.rail
    state=run('resolve_entity',lambda:project(store,request),rail=rail)
    index={e['id']:e for e in state['entities']}
    if request.selected and request.selected not in index:
        raise HTTPException(422,'Unknown selection.')
    task,refs=run('find_component',lambda:intent(request.question,index,rail,request.selected),query=request.question)
    edges=state['edges']
    supply=[e['target'] for e in edges if e['source']==rail]
    warnings=[]
    if loop:=cycle(edges):
        warnings.append('Power cycle detected: '+' → '.join(loop))
    results=[]
    sources=[]
    paths=[]
    hits=[]
    explanation=''
    if task in ('missing','unsupported') or task=='regulators' and not refs:
        explanation='No supported match. Check the revision, literal identifier and reviewed BOM role.'
    elif task in ('downstream','upstream'):
        if len(refs)!=1:
            raise HTTPException(422,'Select one unambiguous starting node.')
        paths=run('trace_power_dependencies',lambda:engine('trace_'+task,board,refs[0])['paths'],
                  refs=refs,direction=task)
        refs=sorted(set(refs+[n for p in paths for n in p]))
        explanation='Reviewed supply paths. Downstream exposure indicates potential impact only.'
    elif task=='connected':
        nets=run('get_connected_nets',lambda:[n for n in state['nets'] if n['rail_id'] in refs or
                 any(p['ref'] in refs for p in n['terminals'])],refs=refs)
        terminals=run('get_component_pins',lambda:[p for n in nets for p in n['terminals']],refs=refs)
        refs=sorted(set(refs+[p['ref'] for p in terminals]))
        explanation='Netlist connectivity: '+(', '.join(n['name'] for n in nets) or 'no matching terminals')
    elif task in ('verify','evidence'):
        if task=='verify' and any(r not in [rail,*supply] for r in refs):
            raise HTTPException(422,'Select the directly supplying rail for this target.')
        if task=='verify' or rail in refs:
            refs=supply
        if task=='verify':
            run('get_measurements',lambda:sample,rail=rail,measurement_id=request.measurement_id)
            requested=re.search(r'(-?\d+(?:\.\d+)?)\s*(?:degrees?|°|celsius)',request.question,re.I)
            if requested and (not sample or sample['ambient_c']!=float(requested[1])):
                warnings.append('Requested temperature differs from the selected sample. Supply a matching reading.')
                sample=None
        parts=sorted({index[r]['part'] for r in refs if index[r].get('part')})
        def retrieve():
            return [hit for part in parts[:6] for hit in store.search(part,request.mode,request.revision,size=3)['hits']]
        hits=run('retrieve_datasheet',retrieve,refs=refs,revision=request.revision)
        resolved=run('lookup_operating_conditions',lambda:supply_index(store,board,rail,request.revision),
                     rail=rail,revision=request.revision)
        for packet in resolved[0]:
            source=packet['source']
            for row in packet['records']:
                if row['part'] in parts:
                    sources.append(dict(document_id=source['id'],filename=source['filename'],revision=source['revision'],
                        sha256=source['sha256'],review_status='approved',method='reviewed row',
                        part=row['part'],pin=row['pin'],**row['evidence']))
        if task=='verify':
            outcome=run('verify_voltage',lambda:verify_resolved(board,rail,resolved,sample),
                        rail=rail,revision=request.revision,measurement_id=sample and sample['id'])
            results=outcome['results']
            paths=outcome['downstream']
            warnings.extend(b['reason'] for b in outcome['blockers'])
            refs=[r['label'].split(' · ')[0] for r in results[1:] if r['status']=='fail'] or supply
            explanation=' '.join(f"{r['label']} · {r['status'].upper()}. "+
                          (r.get('reason') or ('Supply a measured voltage.' if r['reading'] is None else
                          f"{r['reading']} mV vs {r['minMv']}–{r['maxMv']} mV.")) for r in results[1:])
            explanation=explanation or 'No reviewed loads on this rail.'
        else:
            explanation='Review the exact supply rows below.' if sources else 'No exact approved supply row on this rail.'
    else:
        explanation='Board matches: '+', '.join(refs)
    regions=run('highlight_power_path' if paths else 'highlight_region',
                lambda:[r for r in state['regions'] if r['target'] in refs and r['status']=='confirmed'],refs=refs)
    if set(refs)-{r['target'] for r in regions}:
        warnings.append('Confirm missing visual links in the review queue.')
    body=dict(request=request.model_dump(mode='json'),task=task,answer=explanation,refs=refs,regions=regions,
              results=results,paths=paths,sources=sources,hits=hits,warnings=warnings,trace=session.log)
    session.check()
    return dict(id=store.save_report(request.board_id,body),**body)
