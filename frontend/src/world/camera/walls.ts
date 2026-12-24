import { outside } from "../city/ground.ts";
import { FLOOR, type Plan } from "../layout/plan.ts";

const ROOM = 0.45;

/** The roof under a point: how high a flying camera has to stay there. Zero over open ground. */
export function roofAt(plan: Plan, x: number, z: number): number {
  for (const lot of plan.lots) {
    if (lot.kind === "garden") continue;
    const [dx, dz] = [x - lot.front[0], z - lot.front[1]];
    if (Math.abs(dx) + Math.abs(dz) > 70) continue;
    const [sin, cos] = [Math.sin(lot.heading), Math.cos(lot.heading)];
    const out = dx * sin + dz * cos;
    if (Math.abs(dx * cos - dz * sin) < lot.width / 2 + 2 && out < 2 && out > -lot.depth - 2) return lot.floors * FLOOR + 5;
  }
  return 0;
}

/** Whether a walking visitor would stand inside a building, in the canal or outside the city. */
export function blocked(plan: Plan, x: number, z: number): boolean {
  if (outside(plan, x, z) > 13) return true;
  for (const lot of plan.lots) {
    if (lot.kind === "garden") continue;
    const [dx, dz] = [x - lot.front[0], z - lot.front[1]];
    if (Math.abs(dx) + Math.abs(dz) > 70) continue;
    const [sin, cos] = [Math.sin(lot.heading), Math.cos(lot.heading)];
    const side = dx * cos - dz * sin;
    const out = dx * sin + dz * cos;
    if (Math.abs(side) < lot.width / 2 + ROOM && out < ROOM && out > -lot.depth - ROOM) return true;
  }
  for (const cell of plan.cells) {
    if (cell.use !== "canal") continue;
    let inside = true;
    for (let i = 0; i < 4 && inside; i += 1) {
      const [a, b] = [cell.build[i]!, cell.build[(i + 1) % 4]!];
      const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (((b[0] - a[0]) * (z - a[1]) - (b[1] - a[1]) * (x - a[0])) / length < -ROOM - 0.4) inside = false;
    }
    if (inside) return true;
  }
  return false;
}
