import {useEffect,useMemo,useRef} from 'react';
import type {Candidate} from './api';

export function Topology({records,active,affected,select,logical}:{
  logical?:boolean; records:Candidate[]; active:string; affected:string[]; select:(id:string)=>void;
}) {
  const layer = useRef<HTMLCanvasElement>(null);
  const nodes = useMemo(() => records.filter(row => row.kind==='rail'||row.kind==='component'),[records]);
  const edges = useMemo(() => records.filter(row => row.kind==='edge'),[records]);
  const positions = useMemo(() => new Map(nodes.map((node,index) => {
    const evidence=logical ? null : node.evidence.region;
    return [node.id, evidence ? [(evidence.left+evidence.right)/2,(evidence.top+evidence.bottom)/2] :
      [(index%4+1)/5, (Math.floor(index/4)+1)/(Math.ceil(nodes.length/4)+1)]];
  })),[nodes,logical]);

  useEffect(() => {
    const canvas=layer.current;
    const context=canvas?.getContext('2d');
    if (!canvas||!context) return;
    const redraw=()=>{
      const {width,height}=canvas.getBoundingClientRect();
      const ratio=window.devicePixelRatio||1;
      canvas.width=width*ratio;
      canvas.height=height*ratio;
      context.scale(ratio,ratio);
      for(const edge of edges){
        const start=positions.get(edge.source||'');
        const finish=positions.get(edge.target||'');
        if(!start||!finish) continue;
        const x1=start[0]*width,y1=start[1]*height,x2=finish[0]*width,y2=finish[1]*height;
        const angle=Math.atan2(y2-y1,x2-x1);
        const x=x2-40*Math.cos(angle), y=y2-40*Math.sin(angle);
        context.strokeStyle=affected.includes(edge.target||'') ? '#c07a11' : '#588394';
        context.lineWidth=2;
        context.beginPath();
        context.moveTo(x1,y1);context.lineTo(x,y);
        context.moveTo(x-9*Math.cos(angle-.45),y-9*Math.sin(angle-.45));
        context.lineTo(x,y);
        context.lineTo(x-9*Math.cos(angle+.45),y-9*Math.sin(angle+.45));
        context.stroke();
      }
    };
    const observer=new ResizeObserver(redraw);
    observer.observe(canvas);
    redraw();
    return ()=>observer.disconnect();
  },[edges,positions,affected]);

  return <>
    <div className="graph-scroll">
      <div className="graph" style={logical?{height:Math.max(220,100*(1+Math.ceil(nodes.length/4)))}:undefined} aria-label="Power topology">
        <canvas ref={layer} aria-hidden="true"/>
        {nodes.map(node=>{
          const [x,y]=positions.get(node.id)!;
          return <button key={node.id} type="button" aria-pressed={active===node.id}
            className={'node '+(affected.includes(node.id)?'affected':'')}
            style={{left:x*100+'%',top:y*100+'%'}} onClick={()=>select(node.id)}>
            <strong>{node.id}</strong><small>{node.kind==='rail'?'Power rail':node.part}</small>
          </button>;
        })}
      </div>
    </div>
    <details><summary>Directed connections</summary><ul>
      {edges.map(edge=><li key={edge.id}>{edge.source} → {edge.target} ({edge.pin})</li>)}
    </ul></details>
  </>;
}
