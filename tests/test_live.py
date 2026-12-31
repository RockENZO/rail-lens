from uuid import uuid4
import pytest
from pydantic import ValidationError
from backend.workbench.live.contracts import Config,Event,Frame,now

def test_contract():
    for change in [dict(seq=0),dict(timestamp='2026-01-01T10:00:00'),dict(voltage=float('nan')),dict(voltage_unit='W')]:
        with pytest.raises(ValidationError):
            Frame.model_validate(dict({'seq':1,'timestamp':now()},**change))
    with pytest.raises(ValidationError):
        Config(board_id='a',rail='VDD',source='csv')
    e=Event(session_id=uuid4(),board_id='a',kind='samples',cursor=1,data={})
    assert Event.model_validate_json(e.model_dump_json())==e

from pathlib import Path
from fastapi.testclient import TestClient
from backend.workbench.api import create_workbench
from backend.workbench.live.sources import parse,Simulator,normalize
from test_workbench import dsn,intake,review

def setup_board(c):
    board,doc=intake(c,'sensor.xml',Path('demo/sensor.xml').read_bytes(),{})
    review(c,board,'A',doc['candidates']['records']).raise_for_status()
    ref,data=intake(c,'reference.png',Path('demo/reference.png').read_bytes(),dict(revision='DEMO-A',public_url='https://www.ti.com/lit/ds/symlink/tmp116.pdf'))
    review(c,ref,'DEMO-A',data['candidates']['records']).raise_for_status()
    return board

def create(c,board,**data):
    cfg=dict(board_id=board,rail='VDD',revision='DEMO-A',rate=60)
    row=c.post('/api/sessions',json={**cfg,**data}).raise_for_status().json()
    return '/api/sessions/'+row['id']

def test_sources():
    cfg=Config(board_id='a',rail='VDD')
    stamp=now()
    assert Simulator(cfg).read(1,10,stamp)==Simulator(cfg).read(1,10,stamp)
    row=parse('seq,timestamp,voltage,voltage_unit,current,temperature,temperature_unit\n1,2025-01-01T00:00:00Z,1800,mV,0.1,77,F')[0]
    d=normalize(row,stamp,None,1,True)
    assert (d['mv'],d['ma'],d['c'])==(1800,100,25)
    assert normalize(row,stamp,None,1)['quality']=='delayed'

def test_lifecycle(dsn):
    with TestClient(create_workbench(dsn),base_url='http://localhost') as c:
        board=setup_board(c)
        url=create(c,board)
        sock='ws://localhost'+url.replace('/api','/ws')
        c.post(url+'/start').raise_for_status()
        with c.websocket_connect(sock) as ws:
            assert ws.receive_json()['cursor']==1
            event=ws.receive_json()
            assert event['kind']=='samples'
        c.post(url+'/pause').raise_for_status()
        with c.websocket_connect(sock+'?after=2') as ws:
            assert ws.receive_json()['cursor']==3
        c.post(url+'/resume').raise_for_status()
        c.post(url+'/stop').raise_for_status()
        end=c.post(url+'/replay').json()['until']
        with c.websocket_connect(sock+f'?until={end}&speed=10') as ws:
            assert [ws.receive_json()['cursor'] for _ in range(end)]==list(range(1,end+1))
        assert c.post(url+'/reset').json()['state']['cursor']==0
        other=create(c,board,source='manual')
        c.post(other+'/start').raise_for_status()
        row=dict(seq=1,timestamp=now().isoformat(),voltage=2,temperature=25)
        resp=c.post(other+'/measurements',json=[row,row,dict(row,seq=3)]).json()
        assert resp['accepted']==2 and resp['duplicates']==resp['gaps']==1
        assert c.get(url).json()['state']['cursor']==end
    with TestClient(create_workbench(dsn),base_url='http://localhost') as c:
        assert c.get(other).json()['state']['status']=='paused'
        assert len(c.get(url+'/measurements').json())==end

from backend.workbench.live.rules import Processor,verify

def test_rules_and_debounce():
    rule=dict(ref='U9',pin='V+',rows=[dict(limits=[1900,5500],ambient=[-55,150])])
    cfg=Config(board_id='board',rail='VDD')
    proc=Processor(cfg,{'checks':[rule]}, {})
    events=[]
    for seq,(v,t,status) in enumerate([(1900,25,'PASS'),(5500,150,'PASS'),(2000,None,'UNKNOWN'),(2000,151,'UNKNOWN')],1):
        assert verify(rule,dict(mv=v,c=t,quality='valid'))[0]==status
    for seq,v in enumerate([2000,1899,1898,1899,1901,1916,2000],1):
        p=dict(seq=seq,time=str(seq),mv=v,c=25,quality='valid')
        events.extend(proc.process(p,seq))
        if seq==2:assert p['status']=='FAIL' and not events
    assert [e[1]['status'] for e in events]==['OPEN','RECOVERED']
    assert events[-1][1]['min_mv']==1898
    assert proc.snapshot()['statistics']['max_mv']==2000

from backend.workbench.live.agent import Tool,plan,graph,compare
from time import sleep,monotonic

def wait_for(c,url,status):
    end=monotonic()+5
    while monotonic()<end:
        entries=c.get(url+'/measurements?only=investigation&latest=true').json()
        if entries and entries[-1]['data']['status']==status:return entries[-1]['data']
        sleep(.03)
    pytest.fail(str(entries)[-500:])

def test_agent(dsn):
    with TestClient(create_workbench(dsn),base_url='http://localhost') as c:
        url=create(c,setup_board(c),source='manual',mode='ollama')
        c.app.state.live.model.name=''
        c.post(url+'/start')
        rows=[dict(seq=i,timestamp=now().isoformat(),voltage=1.8,temperature=25) for i in (1,2)]
        c.post(url+'/measurements',json=rows).raise_for_status()
        result=wait_for(c,url,'completed')
        assert result['observed_facts']['fail']==2 and result['provider'].startswith('deterministic')
        assert result['potentially_affected_nodes']==['U9']
        assert result['supporting_evidence'][0]['revision']=='DEMO-A'
        c.post(url+'/ask',json={'question':'What changed in the last 30 seconds?'}).raise_for_status()
        assert wait_for(c,url,'completed')['comparisons']['compare_windows']['first_half']['fail']==1

def test_agent_tools():
    with pytest.raises(ValidationError):Tool(name='apply_voltage')
    assert plan('compare previous successful session')[-1].name=='compare_sessions'
    assert graph([dict(source='A',target='B'),dict(source='B',target='A')],'A')['downstream']==['B']
    assert compare([])['rise_before_drop'] is None

import asyncio
from threading import Event as ThreadEvent
from backend.workbench.live.agent import Guidance

class Slow:
    name='test double'
    def __init__(self):
        self.started=ThreadEvent()
        self.cancelled=ThreadEvent()
    async def advise(self,context):
        self.started.set()
        try:await asyncio.sleep(30)
        except asyncio.CancelledError:
            self.cancelled.set()
            # Simulate a provider returning despite cancellation.
            return Guidance(check='ambient')

def test_human_priority(dsn):
    with TestClient(create_workbench(dsn),base_url='http://localhost') as c:
        hub=c.app.state.live
        hub.model=Slow()
        url=create(c,setup_board(c),source='manual',mode='ollama')
        c.post(url+'/start')
        def send(i,v):
            rows=[dict(seq=k,timestamp=now().isoformat(),voltage=v,temperature=25) for k in (i,i+1)]
            c.post(url+'/measurements',json=rows).raise_for_status()
        def decide(action,**args):
            return c.post(url+'/decision',json=dict(action=action,**args)).raise_for_status()
        send(1,1.8)
        assert hub.model.started.wait(4)
        original=wait_for(c,url,'running')
        iid=original['incident_id']
        decide('acknowledge',incident_id=iid)
        send(3,2)
        assert hub.model.cancelled.wait(2)
        assert wait_for(c,url,'running')['version']==2
        decide('resolve',incident_id=iid)
        c.post(url+'/ask',json={'question':'What changed?'}).raise_for_status()
        send(5,1.7)
        assert wait_for(c,url,'running')['version']==3
        assert c.post(url+'/decision',json=dict(action='cancel',version=1)).status_code==409
        decide('cancel',version=3)
        decide('auto_off')
        send(7,2)
        assert c.get(url).json()['state']['seq']==8
        assert wait_for(c,url,'cancelled')['version']==3
        events=c.get(url+'/measurements?only=investigation').json()
        assert not any(e['data']['status']=='completed' for e in events)
        decide('auto_on')

def test_revision_pin_and_review_gate(dsn):
    with TestClient(create_workbench(dsn),base_url='http://localhost') as c:
        board=setup_board(c)
        session=c.get(create(c,board,revision='OTHER')).json()
        assert session['rules']['checks'][0]['number']=='2'
        assert session['rules']['checks'][0]['rows']==[]
        assert create(c,board,component='U9')
        for invalid in [dict(rail='U9'),dict(rail='VDD',component='U7')]:
            assert c.post('/api/sessions',json=dict(board_id=board,**invalid)).status_code==422
        draft,_=intake(c,'sensor.xml',Path('demo/sensor.xml').read_bytes(),{})
        assert c.post('/api/sessions',json=dict(board_id=draft,rail='VDD')).status_code==409

def test_instruments(dsn,monkeypatch):
    from backend.workbench.live.instrument import forward,Mock,Scpi,Serial,frames
    monkeypatch.setattr('backend.workbench.live.instrument.time.sleep',lambda _:None)
    class Device:
        name='mock'
        calls=[]
        def query(self,text):
            self.calls.append(text)
            return 'DMM' if text=='*IDN?' else '1.81'
        def read_until(self,*args):
            return b'{"voltage":1.95}\n'
        def close(self):self.calls.append('closed')
    with TestClient(create_workbench(dsn),base_url='http://localhost') as c:
        board=setup_board(c)
        for kind,connect in [('serial',lambda:Serial(Device())),('scpi',lambda:Scpi(Device())),('mock',Mock)]:
            path=create(c,board,source=kind)
            c.post(path+'/start').raise_for_status()
            forward(c,path,kind,connect,2)
            assert c.get(path).json()['state']['count']==2
        assert Device.calls==['closed','*IDN?','FETCh?','FETCh?','closed']
    attempts=iter([None,Mock()])
    stream=frames(lambda:next(attempts),0,.01)
    assert next(stream).quality=='disconnected'
    assert next(stream).voltage==2
    stream.close()

def test_reports(dsn):
    with TestClient(create_workbench(dsn),base_url='http://localhost') as c:
        url=create(c,setup_board(c),source='manual')
        c.post(url+'/start')
        c.post(url+'/measurements',json=[dict(seq=1,timestamp=now().isoformat(),voltage=2,temperature=25)])
        c.post(url+'/ask',json={'question':'<script>alert(1)</script>'})
        wait_for(c,url,'completed')
        report=c.get(url+'/report').raise_for_status().json()
        assert report['timeline'][-1]['cursor']==report['session']['state']['cursor']
        html=c.get(url+'/report?format=html').raise_for_status().text
        assert '<script>' not in html and '&lt;script&gt;' in html and '<svg' in html
