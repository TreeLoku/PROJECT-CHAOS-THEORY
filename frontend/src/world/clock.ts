/**
 * The time shown in the world. The backend only knows whole virtual hours; between two of them the picture moves on smoothly.
 * Hour N on screen is the hour that tick N recorded, so what people do has already been booked (contract: docs/WORLD_3D.md).
 */
import type { Clock, Hours } from "./contract.ts";

export interface TimeSource {
  current_tick: number;
  status: string;
  /** Virtual hours per real minute. */
  speed: number;
  next_tick_at: string | null;
}

/** From this speed on, hours pass faster than the page refetches, so the clock runs ahead on its own between two answers. */
const FREE_RUNNING = 15;
/** Seconds to play one stepped hour while the simulation is paused. */
const STEP_SECONDS = 4;

export function targetTime(source: TimeSource, now: number): Hours {
  const tick = Math.max(0, source.current_tick);
  if (source.status !== "running" || !source.next_tick_at) return tick + 0.5;
  const elapsed = 1 + ((now - Date.parse(source.next_tick_at)) / 60_000) * source.speed;
  return tick + Math.max(0, source.speed >= FREE_RUNNING ? elapsed : Math.min(0.999, elapsed));
}

export class WorldClock {
  private source: TimeSource | null = null;
  private shown: Hours | null = null;
  private last = 0;
  /** While paused: how far a step still has to be played. */
  private playTo = 0;
  private readonly now: () => number;
  /** Development only: stands still at this moment. */
  pinned: Hours | null = null;

  constructor(now: () => number = () => Date.now()) {
    this.now = now;
  }

  sync(source: TimeSource): void {
    this.source = source;
  }

  /** The same value for everyone who asks within one frame; time moves when the frame loop calls `advance`. */
  readonly read: Clock = () => this.shown ?? 0;

  /** Virtual hours that pass per real second, for animation speed. */
  rate(): number {
    return this.source?.status === "running" ? this.source.speed / 60 : 0;
  }

  advance(): void {
    if (this.pinned !== null) {
      this.shown = this.pinned;
      return;
    }
    const source = this.source;
    if (!source) return;
    const now = this.now();
    const seconds = Math.min(0.25, Math.max(0, (now - this.last) / 1000));
    this.last = now;
    const target = targetTime(source, now);
    const tick = Math.max(0, source.current_tick);
    if (source.status === "running") this.playTo = 0;
    if (this.shown === null || target < this.shown - 2 || target > this.shown + 48) {
      this.shown = target; // the first answer, a new world, or a long absence
    } else if (source.status === "running") {
      // Catch up gently, never run backwards.
      const pace = (source.speed / 60) * seconds;
      const gap = target - this.shown;
      if (gap > 0) this.shown += Math.min(gap, pace + gap * Math.min(1, seconds * 1.5));
    } else {
      // A step while paused: play the hours that were added, then stand still again.
      if (this.shown < tick) this.playTo = tick + 0.5;
      const hours = this.playTo - this.shown;
      if (hours > 0) this.shown = Math.min(this.playTo, this.shown + (Math.max(1, hours / 2) / STEP_SECONDS) * seconds);
      this.shown = Math.min(this.shown, tick + 0.999);
    }
  }
}

export const hourOf = (time: Hours): number => ((time % 24) + 24) % 24;
export const dayOf = (time: Hours): number => Math.floor(time / 24) + 1;
