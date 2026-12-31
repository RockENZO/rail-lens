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
};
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
export function envelope(rows: Point[], key: Channel, width: number) {
  const step = Math.max(1, Math.ceil(rows.length / width)),
    points: number[] = [];
  for (let i = 0; i < rows.length; i += step) {
    let low = i,
      high = i,
      gap = -1,
      failed = -1,
      unknown = -1;
    for (let j = i; j < Math.min(i + step, rows.length); j++) {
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
