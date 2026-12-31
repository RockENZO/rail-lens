import { useEffect, useMemo, useRef, useState } from 'react';
import { axis, envelope, nearest, runs, view, type Channel, type Point } from './data';
const channels: [Channel, string, string, string][] = [
  ['mv', 'Voltage', 'mV', '#63ebc4'],
  ['ma', 'Current', 'mA', '#79baff'],
  ['c', 'Ambient', '°C', '#ffc971'],
];
export function Scope({
  rows,
  rate,
  freeze,
  pick,
  selected,
  held,
  fit,
  unfit,
}: {
  fit: boolean;
  unfit: () => void;
  held: boolean;
  selected: number;
  rows: Point[];
  rate: number;
  freeze: () => void;
  pick: (p: Point) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [windowSec, zoom] = useState(10),
    [offset, pan] = useState(0),
    [cursor, move] = useState<number | null>(null);
  const drag = useRef<number[]>([]);
  const seconds = fit ? 0 : windowSec;
  useEffect(() => {
    if (!held) pan(0);
  }, [held]);
  const times = useMemo(() => axis(rows, 1000 / rate), [rows, rate]);
  // Distances are elapsed source time in milliseconds, so uneven sampling keeps its real shape.
  const total = rows.length ? times[rows.length - 1] - times[0] : 0;
  const span = seconds ? Math.min(seconds * 1000, total) : total;
  const right = (times.at(-1) ?? 0) - Math.min(offset, total - span),
    left = right - span;
  const { from, to, first, end } = view(times, left, right);
  const data = rows.slice(from, to),
    at = times.slice(from, to);
  // Choose among visible samples. Between two distant samples, fall back to the nearer one outside.
  const inside = end > first,
    start = inside ? first - from : 0,
    stop = inside ? end - from : data.length;
  const choose = (time: number) => start + nearest(at.slice(start, stop), time);
  const last = data[stop - 1];
  const index = cursor === null ? stop - 1 : choose(left + cursor * span);
  const point = data[index];
  useEffect(() => {
    const el = canvas.current!;
    function draw() {
      const ctx = el.getContext('2d')!,
        w = el.clientWidth,
        h = el.clientHeight,
        scale = devicePixelRatio;
      el.width = w * scale;
      el.height = h * scale;
      ctx.scale(scale, scale);
      const x = (i: number) => 12 + (span ? ((w - 85) * (at[i] - left)) / span : w - 85);
      ctx.font = '12px ui-monospace,monospace';
      channels.forEach(([key, title, unit, color], channel) => {
        const top = (channel * (h - 22)) / 3,
          base = top + (h - 22) / 3 - 13;
        const points = inside
          ? envelope(data.slice(start, stop), key, Math.max(10, w - 85), at.slice(start, stop)).map(
              (i) => i + start,
            )
          : [];
        if (start > 0 || (!inside && data.length)) points.unshift(0);
        if (stop < data.length || (!inside && data.length > 1)) points.push(data.length - 1);
        let low = Infinity,
          high = -Infinity;
        for (const i of points) {
          const value = data[i][key];
          if (value != null && data[i].quality === 'valid') {
            low = Math.min(low, value);
            high = Math.max(high, value);
          }
        }
        if (!Number.isFinite(low)) {
          low = 0;
          high = 1;
        }
        const minimum = key === 'mv' ? last?.limits?.[0] : undefined,
          maximum = key === 'mv' ? last?.limits?.[1] : undefined;
        if (minimum != null) low = Math.min(low, minimum);
        if (maximum != null && maximum - high < Math.max(100, high - low)) high = Math.max(high, maximum);
        const pad = Math.max((high - low) * 0.12, key === 'mv' ? 10 : 1);
        low -= pad;
        high += pad;
        const y = (v: number) => base - ((base - top - 40) * (v - low)) / (high - low);
        ctx.strokeStyle = '#233346';
        ctx.beginPath();
        for (let i = 0; i <= 8; i++) {
          const px = 12 + ((w - 85) * i) / 8;
          ctx.moveTo(px, top + 36);
          ctx.lineTo(px, base);
        }
        for (let i = 0; i <= 4; i++) {
          const py = base - ((base - top - 36) * i) / 4;
          ctx.moveTo(12, py);
          ctx.lineTo(w - 73, py);
        }
        ctx.stroke();
        ctx.fillStyle = color;
        ctx.fillText(
          title + '   ' + (point?.[key]?.toFixed(key === 'mv' ? 0 : 2) ?? '—') + ' ' + unit,
          12,
          top + 23,
        );
        ctx.fillStyle = '#a4b7cb';
        ctx.fillText(high.toFixed(1), w - 66, top + 45);
        ctx.fillText(low.toFixed(1), w - 66, base);
        if (minimum != null) {
          ctx.fillText(minimum + '–' + maximum + ' mV', Math.max(176, w - 174), top + 23);
          for (const value of [minimum, maximum]) {
            if (value == null || value > high || value < low) continue;
            ctx.strokeStyle = '#e5a75b';
            ctx.setLineDash([5, 5]);
            ctx.beginPath();
            ctx.moveTo(12, y(value));
            ctx.lineTo(w - 73, y(value));
            ctx.stroke();
            ctx.setLineDash([]);
          }
        }
        ctx.strokeStyle = color;
        ctx.lineWidth = 1.6;
        ctx.save();
        ctx.beginPath();
        ctx.rect(10, top, w - 81, base - top + 2);
        ctx.clip();
        ctx.beginPath();
        ctx.fillStyle = color;
        const sparse = points.length < (w - 85) / 8;
        for (const run of runs(data, key, points)) {
          run.forEach((i, n) => {
            const px = x(i),
              py = y(data[i][key]!);
            if (n) ctx.lineTo(px, py);
            else ctx.moveTo(px, py);
            // A sample without a neighbour has no line, so it always needs a mark.
            if (sparse || run.length === 1) ctx.fillRect(px - 2, py - 2, 4, 4);
          });
        }
        ctx.stroke();
        ctx.lineWidth = 1;
        if (channel === 0) {
          ctx.fillStyle = '#ff775e';
          for (const i of points)
            if ((selected < 0 ? data[i].status : data[i].checks?.[selected]?.[0]) === 'FAIL')
              ctx.fillRect(x(i), base - 3, 2, 4);
        }
        ctx.restore();
      });
      ctx.strokeStyle = '#dbe9fc99';
      ctx.beginPath();
      if (point && at[index] >= left && at[index] <= right) {
        ctx.moveTo(x(index), 30);
        ctx.lineTo(x(index), h - 30);
      }
      ctx.stroke();
      ctx.fillStyle = '#afc4d7';
      if (last) {
        el.dataset.drawn = last.time;
        ctx.fillText(new Date(left).toISOString().slice(11, 23), 12, h - 9);
        ctx.fillText(new Date(right).toISOString().slice(11, 23) + ' UTC', w - 151, h - 9);
      }
    }
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(el);
    return () => observer.disconnect();
  }, [rows, times, index, offset, seconds, selected]);
  return (
    <>
      <div className="strip">
        {[2, 10, 30, 60, 0].map((s) => (
          <button
            key={s}
            aria-pressed={s === seconds}
            onClick={() => {
              zoom(s);
              unfit();
              pan(0);
            }}
          >
            {s ? s + 's' : 'All'}
          </button>
        ))}
        <span>{point ? '#' + point.seq + ' · ' + point.quality : 'Awaiting samples'}</span>
      </div>
      <canvas
        ref={canvas}
        aria-label="Synchronized voltage current and temperature waveforms"
        onPointerDown={(e) => {
          drag.current = [e.clientX, offset];
          e.currentTarget.setPointerCapture(e.pointerId);
          freeze();
          if (data.length) {
            const spot = Math.max(
              0,
              Math.min(
                1,
                (e.clientX - e.currentTarget.getBoundingClientRect().left - 12) /
                  (e.currentTarget.clientWidth - 85),
              ),
            );
            pick(data[choose(left + spot * span)]);
          }
        }}
        onPointerUp={() => (drag.current = [])}
        onPointerCancel={() => (drag.current = [])}
        onPointerLeave={() => move(null)}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          move(Math.max(0, Math.min(1, (e.clientX - box.left - 12) / (box.width - 85))));
          if (drag.current.length)
            pan(
              Math.max(
                0,
                Math.min(
                  total - span,
                  drag.current[1] + ((drag.current[0] - e.clientX) * span) / (box.width - 85),
                ),
              ),
            );
        }}
      />
      <small>
        {point?.time}　{point?.flags?.join(' · ')}
      </small>
    </>
  );
}
