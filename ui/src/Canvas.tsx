import { useRef, useState, useLayoutEffect } from 'react';
import type { Region, Citation } from './api';
import type { Box } from './visual';

function style(r: Region) {
  return {
    left: r.left * 100 + '%',
    top: r.top * 100 + '%',
    width: (r.right - r.left) * 100 + '%',
    height: (r.bottom - r.top) * 100 + '%',
  };
}
type Props = {
  image: string;
  boxes: Box[];
  selected: string;
  highlights: string[];
  citation?: Citation;
  choose: (r: Box) => void;
  draw: (r: Region) => void;
  back: () => void;
  annotation: string;
};
export function Canvas({
  image,
  boxes,
  selected,
  highlights,
  citation,
  choose,
  draw,
  back,
  annotation,
}: Props) {
  const [zoom, setZoom] = useState(1),
    [drawing, setDrawing] = useState(false);
  const [draft, setDraft] = useState<Region>();
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const focus = () => {
    if (citation?.region && wrap.current) {
      const el = wrap.current,
        rect = el.querySelector('.outline')?.getBoundingClientRect();
      if (rect)
        el.scrollBy(
          rect.x + rect.width / 2 - el.getBoundingClientRect().x - el.clientWidth / 2,
          rect.y + rect.height / 2 - el.getBoundingClientRect().y - el.clientHeight / 2,
        );
    }
  };
  useLayoutEffect(focus, [citation, zoom, ready]);
  const drag = useRef<number[]>([]);
  const change = (n: number) => setZoom(Math.min(5, Math.max(0.5, n)));
  return (
    <div className="stage">
      <div className="bar">
        <b>{citation ? 'Evidence · p.' + citation.page : 'Original image'}</b>
        {citation ? (
          <button onClick={back}>Back to diagram</button>
        ) : (
          <button aria-pressed={drawing} onClick={() => setDrawing(!drawing)}>
            Draw box
          </button>
        )}
        <button aria-label="Zoom out" onClick={() => change(zoom - 0.25)}>
          −
        </button>
        <button
          onClick={() => {
            change(1);
            wrap.current?.scrollTo(0, 0);
          }}
        >
          {Math.round(zoom * 100)}%
        </button>
        <button aria-label="Zoom in" onClick={() => change(zoom + 0.25)}>
          +
        </button>
      </div>
      <div
        ref={wrap}
        className={'viewport ' + (drawing ? 'drawing' : '')}
        onWheel={(e) => {
          if (e.ctrlKey) change(zoom - Math.sign(e.deltaY) * 0.1);
        }}
        onPointerDown={(e) => {
          if (!ready || !image || (!drawing && (e.target as HTMLElement).closest('button'))) return;
          const el = e.currentTarget,
            rect = el.children[0].getBoundingClientRect();
          drag.current = [
            e.clientX,
            e.clientY,
            el.scrollLeft,
            el.scrollTop,
            rect.left,
            rect.top,
            rect.width,
            rect.height,
          ];
          el.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (!drag.current.length) return;
          const [x, y, l, t, x0, y0, w, h] = drag.current;
          if (!drawing) {
            e.currentTarget.scrollTo(l + x - e.clientX, t + y - e.clientY);
            return;
          }
          const clamp = (n: number) => Math.min(1, Math.max(0, n));
          setDraft({
            left: clamp((Math.min(x, e.clientX) - x0) / w),
            right: clamp((Math.max(x, e.clientX) - x0) / w),
            top: clamp((Math.min(y, e.clientY) - y0) / h),
            bottom: clamp((Math.max(y, e.clientY) - y0) / h),
          });
        }}
        onPointerCancel={() => {
          drag.current = [];
          setDraft(undefined);
        }}
        onPointerUp={() => {
          drag.current = [];
          if (draft && draft.right > draft.left && draft.bottom > draft.top) {
            draw(draft);
            setDrawing(false);
          }
          setDraft(undefined);
        }}
      >
        {image ? (
          <div className="sheet" style={{ width: zoom * 100 + '%' }}>
            <img
              onLoad={() => setReady(true)}
              onError={() => setFailed(true)}
              alt={citation ? 'Cited page' : 'Board drawing'}
              draggable={false}
              src={'/api/documents/' + (citation?.document_id || image) + '/pages/' + (citation?.page || 1)}
            />
            {!ready ? (
              <p role="status">{failed ? 'Page unavailable. Check the source document.' : 'Loading page…'}</p>
            ) : citation
              ? citation.region && (
                  <div data-testid="citation" className="outline" style={style(citation.region)} />
                )
              : boxes
                  .filter((r) => r.status !== 'rejected')
                  .map((r) => (
                    <button
                      key={r.region_id}
                      aria-label={'Region ' + r.label}
                      onClick={() => choose(r)}
                      className={[
                        'box',
                        r.status,
                        selected === r.region_id ? 'picked' : '',
                        highlights.includes(r.region_id) ? 'lit' : '',
                      ].join(' ')}
                      style={style(r.region)}
                    >
                      <span>
                        {r.target || r.label}
                        {r.status === 'pending' ? ' ?' : ''}
                      </span>
                    </button>
                  ))}
            {draft && <div className="outline" style={style(draft)} />}
          </div>
        ) : (
          <p>Choose a reviewed board and an image of the same revision.</p>
        )}
      </div>
      <div className="bar legend">
        <span>▢ Pending</span>
        <span>▣ Confirmed</span>
        <b>{annotation}</b>
      </div>
    </div>
  );
}
