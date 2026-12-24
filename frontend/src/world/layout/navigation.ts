/**
 * Ways through the city. Pedestrians use the pavements around every cell and the crossings between them; vehicles use the
 * right-hand lane of the streets. Both are found on the plan, so nobody walks through a wall or drives into the canal.
 */
import type { Leg, PlaceId, Point, Route } from "../contract.ts";
import { add, dist, lengthOf, lerp, rounded, scale, sub, unit } from "./geometry.ts";
import { ceoHome, type Plan, type Side } from "./plan.ts";

/** Beyond this distance people take the car: farther than this is no walk but a run in the time between a booked purchase and the next hour. */
export const WALKABLE = 120;
const LANE = 1.75;

interface Graph {
  points: Point[];
  edges: { to: number; length: number }[][];
}

function join(graph: Graph, a: number, b: number) {
  const length = dist(graph.points[a]!, graph.points[b]!);
  graph.edges[a]!.push({ to: b, length });
  graph.edges[b]!.push({ to: a, length });
}

/** Four corners per cell in the order north-west, north-east, south-east, south-west. */
function pavements(plan: Plan): Graph {
  const graph: Graph = { points: plan.cells.flatMap((c) => [...c.walk]), edges: plan.cells.flatMap(() => [[], [], [], []]) };
  const columns = plan.cols;
  for (const cell of plan.cells) {
    const id = cell.index * 4;
    // Around the block. Along the canal there is no way through the water, only over the bridges.
    join(graph, id, id + 1);
    join(graph, id + 2, id + 3);
    if (cell.use !== "canal") {
      join(graph, id + 1, id + 2);
      join(graph, id + 3, id);
    }
    if (cell.col + 1 < plan.cols) {
      const east = (cell.index + 1) * 4;
      join(graph, id + 1, east);
      join(graph, id + 2, east + 3);
    }
    if (cell.row + 1 < plan.rows && cell.use !== "canal") {
      const south = (cell.index + columns) * 4;
      join(graph, id + 3, south);
      join(graph, id + 2, south + 1);
    }
  }
  return graph;
}

function streets(plan: Plan): Graph {
  const graph: Graph = { points: [...plan.nodes], edges: plan.nodes.map(() => []) };
  const width = plan.cols + 1;
  plan.nodes.forEach((_, i) => {
    if (i % width < plan.cols) join(graph, i, i + 1);
    if (i + width < plan.nodes.length) join(graph, i, i + width);
  });
  return graph;
}

/** Shortest ways from one crossing to all others. */
function dijkstra(graph: Graph, from: number): { cost: Float64Array; via: Int32Array } {
  const cost = new Float64Array(graph.points.length).fill(Infinity);
  const via = new Int32Array(graph.points.length).fill(-1);
  const queue: [number, number][] = [[0, from]];
  cost[from] = 0;
  while (queue.length) {
    let next = 0;
    for (let i = 1; i < queue.length; i += 1) if (queue[i]![0] < queue[next]![0]) next = i;
    const [done, at] = queue[next]!;
    queue[next] = queue[queue.length - 1]!;
    queue.pop();
    if (done > cost[at]!) continue;
    for (const { to, length } of graph.edges[at]!) {
      const total = done + length;
      if (total < cost[to]! - 1e-9) {
        cost[to] = total;
        via[to] = at;
        queue.push([total, to]);
      }
    }
  }
  return { cost, via };
}

class Ways {
  private readonly known = new Map<number, ReturnType<typeof dijkstra>>();
  readonly graph: Graph;
  constructor(graph: Graph) {
    this.graph = graph;
  }
  between(from: number, to: number): { length: number; points: Point[] } {
    let tree = this.known.get(from);
    if (!tree) this.known.set(from, (tree = dijkstra(this.graph, from)));
    const points: Point[] = [];
    for (let at = to; at !== -1; at = tree.via[at]!) points.push(this.graph.points[at]!);
    return { length: tree.cost[to]!, points: points.reverse() };
  }
}

interface Stop {
  at: Point;
  /** The two crossings at either end of the street this stop is on. */
  ends: readonly [number, number];
}

function shortest(ways: Ways, a: Stop, b: Stop): Point[] {
  const same = (a.ends[0] === b.ends[0] && a.ends[1] === b.ends[1]) || (a.ends[0] === b.ends[1] && a.ends[1] === b.ends[0]);
  if (same) return [a.at, b.at];
  let best: Point[] = [];
  let length = Infinity;
  for (const from of a.ends) {
    for (const to of b.ends) {
      const way = ways.between(from, to);
      const total = dist(a.at, ways.graph.points[from]!) + way.length + dist(ways.graph.points[to]!, b.at);
      if (total < length) [best, length] = [[a.at, ...way.points, b.at], total];
    }
  }
  return best;
}

function nearestOn(a: Point, b: Point, p: Point): Point {
  const d = sub(b, a);
  const t = ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / (d[0] * d[0] + d[1] * d[1]);
  return lerp(a, b, Math.min(1, Math.max(0, t)));
}

/** Shifts a way along the street to the right-hand lane. */
function rightLane(points: readonly Point[], by = LANE): Point[] {
  return points.map((p, i) => {
    const before = i > 0 ? unit(sub(p, points[i - 1]!)) : null;
    const after = i < points.length - 1 ? unit(sub(points[i + 1]!, p)) : null;
    const right = (d: Point): Point => [-d[1], d[0]];
    if (!before || !after) return add(p, scale(right((before ?? after)!), by));
    const middle = unit(add(right(before), right(after)));
    const reach = Math.max(0.5, middle[0] * right(after)[0] + middle[1] * right(after)[1]);
    return add(p, scale(middle, by / reach));
  });
}

export class Navigation {
  private readonly walks: Ways;
  private readonly drives: Ways;
  private readonly routes = new Map<string, Route | null>();
  private readonly plan: Plan;

  constructor(plan: Plan) {
    this.plan = plan;
    this.walks = new Ways(pavements(plan));
    this.drives = new Ways(streets(plan));
  }

  private stop(id: PlaceId, kind: "walk" | "drive"): Stop | null {
    const place = this.plan.places.get(id);
    if (!place) return null;
    return this.stopAt(place.door.at, place.cell, place.side, kind);
  }

  private stopAt(at: Point, cellIndex: number, side: Side, kind: "walk" | "drive"): Stop {
    const cell = this.plan.cells[cellIndex]!;
    if (kind === "walk") {
      const ends = side === "north" ? [cell.index * 4, cell.index * 4 + 1] as const : [cell.index * 4 + 2, cell.index * 4 + 3] as const;
      const points = this.walks.graph.points;
      return { ends, at: nearestOn(points[ends[0]]!, points[ends[1]]!, at) };
    }
    const first = (cell.row + (side === "south" ? 1 : 0)) * (this.plan.cols + 1) + cell.col;
    const [a, b] = [this.plan.nodes[first]!, this.plan.nodes[first + 1]!];
    return { ends: [first, first + 1], at: nearestOn(a, b, at) };
  }

  /** From door to door over the pavements. */
  walk(from: PlaceId, to: PlaceId): Point[] | null {
    const [a, b] = [this.stop(from, "walk"), this.stop(to, "walk")];
    if (!a || !b) return null;
    const doors = [this.plan.places.get(from)!.door.at, this.plan.places.get(to)!.door.at] as const;
    return tidy([doors[0], ...rounded(shortest(this.walks, a, b), 1.2, 3), doors[1]]);
  }

  /** From kerb to kerb over the streets. */
  drive(from: PlaceId, to: PlaceId): Point[] | null {
    const [a, b] = [this.stop(from, "drive"), this.stop(to, "drive")];
    if (!a || !b) return null;
    return tidy(rounded(rightLane(tidy(shortest(this.drives, a, b))), 4));
  }

  route(from: PlaceId, to: PlaceId): Route | null {
    const key = `${from}>${to}`;
    const known = this.routes.get(key);
    if (known !== undefined) return known;
    const route = this.find(from, to);
    if (this.routes.size > 20_000) this.routes.clear();
    this.routes.set(key, route);
    return route;
  }

  private find(from: PlaceId, to: PlaceId): Route | null {
    const walk = this.walk(from, to);
    if (!walk) return null;
    const length = lengthOf(walk);
    if (length <= WALKABLE) return { legs: [{ mode: "walk", points: walk, length }], length };
    const drive = this.drive(from, to)!;
    const [out, back] = [this.plan.places.get(from)!.door.at, this.plan.places.get(to)!.door.at];
    // The car waits at the kerb: people step in from the pavement side of the lane.
    const legs = [leg("walk", [out, toward(drive[0]!, out, 1.6)]), leg("ride", drive), leg("walk", [toward(drive.at(-1)!, back, 1.6), back])];
    return { legs, length: legs.reduce((sum, l) => sum + l.length, 0) };
  }
}

const leg = (mode: Leg["mode"], points: Point[]): Leg => ({ mode, points, length: lengthOf(points) });
const toward = (a: Point, b: Point, by: number): Point => add(a, scale(unit(sub(b, a)), by));

/** Without repeated points, which have no direction. */
function tidy(points: readonly Point[]): Point[] {
  return points.filter((p, i) => i === 0 || dist(p, points[i - 1]!) > 0.02);
}

/** `home:ceo:3` depends on where the CEO's company settled, so it is resolved before the plan is asked. */
export function resolveCeoHomes(plan: Plan, ceos: readonly { id: number; home_region_id?: number | null }[]): ReadonlyMap<PlaceId, PlaceId> {
  return new Map(ceos.map((c) => [`home:ceo:${c.id}`, ceoHome(plan, c.id, c.home_region_id ?? null) ?? "city_hall"]));
}
