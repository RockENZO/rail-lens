export type Point = {
  seq: number;
  time: string;
  mv: number | null;
  ma: number | null;
  c: number | null;
  quality: string;
  checks?: [string, number | null][];
  status?: string;
  limits?: number[];
  flags?: string[];
  cursor: number;
  /** Source time in milliseconds, parsed once on arrival. */
  at: number;
};
export function received(cursor: number, rows: Omit<Point, 'cursor' | 'at'>[] = []): Point[] {
  return rows.map((row) => ({ ...row, cursor, at: Date.parse(row.time) }));
}
/**
 * Horizontal positions in milliseconds, never decreasing. A frame flagged delayed or out of order, or one
 * that contradicts its valid neighbours, is spaced between them instead of trusting its own timestamp.
 */
export function axis(rows: Pick<Point, 'at' | 'quality'>[], period: number) {
  const out = new Array<number>(rows.length),
    limit = new Array<number>(rows.length);
  let next = Infinity;
  for (let i = rows.length - 1; i >= 0; i--) {
    if (rows[i].quality === 'valid') next = Math.min(next, rows[i].at);
    limit[i] = next;
  }
  let known = -1;
  for (let i = 0; i < rows.length; i++) {
    const { at, quality } = rows[i];
    if (quality === 'delayed' || quality === 'out_of_order' || !Number.isFinite(at)) continue;
    if (at > limit[i] || (known >= 0 && at < out[known])) continue;
    out[i] = at;
    for (let j = known + 1; j < i; j++)
      out[j] =
        known < 0 ? at - (i - j) * period : out[known] + ((at - out[known]) * (j - known)) / (i - known);
    known = i;
  }
  const base = known < 0 ? rows[0]?.at || 0 : out[known];
  for (let j = known + 1; j < rows.length; j++) out[j] = base + (j - Math.max(0, known)) * period;
  return out;
}
/** First index whose position is at or after the given time. */
export function seek(at: number[], time: number) {
  let low = 0,
    high = at.length;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (at[mid] < time) low = mid + 1;
    else high = mid;
  }
  return low;
}
export function nearest(at: number[], time: number) {
  const i = seek(at, time);
  if (i === at.length) return i - 1;
  return i > 0 && time - at[i - 1] < at[i] - time ? i - 1 : i;
}
export class Ring<T> {
  private rows: T[] = [];
  private start = 0;
  private capacity: number;
  constructor(size: number) {
    this.capacity = size;
  }
  push(row: T) {
    if (this.rows.length < this.capacity) this.rows.push(row);
    else {
      this.rows[this.start] = row;
      this.start = (this.start + 1) % this.capacity;
    }
  }
  list() {
    return this.start
      ? [...this.rows.slice(this.start), ...this.rows.slice(0, this.start)]
      : this.rows.slice();
  }
}
export type Channel = 'mv' | 'ma' | 'c';
/** Keep extrema and quality changes per bin. Bins split the time span when positions are given. */
export function envelope(rows: Point[], key: Channel, width: number, at?: number[]) {
  const step = Math.max(1, Math.ceil(rows.length / width)),
    points: number[] = [];
  const bin = at && step > 1 ? (at[at.length - 1] - at[0]) / width || 1 : 0;
  for (let i = 0, end = 0; i < rows.length; i = end) {
    end = Math.min(i + step, rows.length);
    if (bin) {
      const edge = at![0] + (Math.floor((at![i] - at![0]) / bin) + 1) * bin;
      end = i + 1;
      while (end < rows.length && at![end] < edge) end++;
    }
    let low = i,
      high = i,
      gap = -1,
      failed = -1,
      unknown = -1;
    for (let j = i; j < end; j++) {
      const v = rows[j][key];
      if (rows[j].status === 'FAIL') failed = j;
      if (rows[j].status === 'UNKNOWN') unknown = j;
      if (v == null || (rows[j].quality && rows[j].quality !== 'valid')) {
        gap = j;
        continue;
      }
      if (v < (rows[low][key] ?? Infinity)) low = j;
      if (v > (rows[high][key] ?? -Infinity)) high = j;
    }
    points.push(
      ...Array.from(new Set([low, high, gap, failed, unknown]))
        .filter((n) => n >= 0)
        .sort((a, b) => a - b),
    );
  }
  return points;
}
/** Split drawn indices into connected runs. Invalid readings and missing sequence numbers end a run. */
export function runs(rows: Point[], key: Channel, points: number[]) {
  const lost: number[] = [];
  rows.forEach((p, i) => lost.push(i ? lost[i - 1] + (p.seq > rows[i - 1].seq + 1 ? 1 : 0) : 0));
  const out: number[][] = [];
  let previous = -1;
  for (const i of points) {
    if (rows[i][key] == null || rows[i].quality !== 'valid') {
      previous = -1;
      continue;
    }
    if (previous >= 0 && lost[i] === lost[previous]) out[out.length - 1].push(i);
    else out.push([i]);
    previous = i;
  }
  return out;
}
/** Samples inside the view, plus one on each side so lines crossing an edge can be drawn. */
export function view(at: number[], left: number, right: number) {
  const first = seek(at, left),
    end = seek(at, right + 0.001);
  return { from: Math.max(0, first - 1), to: Math.min(at.length, end + 1), first, end };
}
