/**
 * Works out where everybody is. The books fix the facts: visits, purchases, employer and shift. This file turns them into one
 * day per person without gaps: stays, and the journeys between them. It is a pure function of its input, so two browsers agree
 * and a reload changes nothing. A recorded purchase or a planned visit always wins from the ordinary day.
 */
import type { Schema } from "../../api/client.ts";
import type { Hours, Leg, PlaceId, Point, Route, WorldMap } from "../contract.ts";
import type { CityState, Resident } from "../data.ts";

export type Visit = Schema<"Visit">;
export type Ceo = Schema<"CityCeo">;
export type Purchase = Schema<"CityPurchase">;
export type Outing = Schema<"Outing">;

export type Doing = "home" | "work" | "visit" | "host" | "shop" | "leisure" | "travel";

export interface Step {
  start: Hours;
  end: Hours;
  doing: Doing;
  /** Where the person is, or is going to. */
  place: PlaceId;
  /** Only on a journey. */
  from: PlaceId | null;
  visit: Visit | null;
  purchase: Purchase | null;
  /** The private plan of a CEO that this step belongs to. */
  outing: Outing | null;
  /** The other CEO at a meeting, or on an evening out. */
  other: number | null;
}

/** 1.6 m/s, at the normal speed of one virtual hour per real minute. */
export const METRES_PER_HOUR = 96;
/** A car covers this many times the distance. */
const RIDE = 7;
/** Commutes stay within the hour before and after a shift, so nobody is on the way at the moment new facts arrive. */
const LONGEST_COMMUTE = 0.96;
const SHORT = 0.05;

/** A number from 0 to 1 that belongs to a person and never changes. */
export function trait(id: number, salt: number): number {
  let h = Math.imul(id ^ (salt * 0x9e3779b1), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

const effort = (route: Route) => route.legs.reduce((sum, leg) => sum + (leg.mode === "ride" ? leg.length / RIDE : leg.length), 0);

/** Virtual hours a journey takes at an ordinary walking pace. */
export function journeyTime(route: Route | null): Hours {
  return route ? Math.max(SHORT, effort(route) / METRES_PER_HOUR) : SHORT;
}

interface Stay {
  start: Hours;
  end: Hours;
  doing: Exclude<Doing, "travel">;
  place: PlaceId;
  /** Fixed by the books. Others give way. */
  fixed: boolean;
  /** Nobody can act on a purchase before the hour it was recorded in. */
  notBefore?: Hours;
  /** The person has to be back in their ordinary day by then. */
  backBy?: Hours;
  visit?: Visit;
  purchase?: Purchase;
  outing?: Outing;
  other?: number | null;
}

const LEAST_STAY = 0.6;

/** Takes the fixed stays out of the ordinary ones. Remainders too short to be worth the walk are dropped. */
function giveWay(ordinary: readonly Stay[], fixed: readonly Stay[]): Stay[] {
  let left = [...ordinary];
  for (const f of fixed) {
    left = left.flatMap((stay) => {
      if (stay.end <= f.start || stay.start >= f.end) return [stay];
      return [{ ...stay, end: f.start }, { ...stay, start: f.end }].filter((part) => part.end - part.start >= LEAST_STAY);
    });
  }
  return [...left, ...fixed].sort((a, b) => a.start - b.start);
}

/** Joins stays into a day from `from` to `to` that starts and ends at home, with a journey wherever the place changes. */
function weave(stays: readonly Stay[], home: PlaceId, from: Hours, to: Hours, map: WorldMap, longest: Hours): Step[] {
  const steps: Step[] = [];
  const blank = { visit: null, purchase: null, outing: null, other: null };
  const push = (step: Step) => {
    if (step.end - step.start > 1e-9) steps.push(step);
  };
  let here: Stay = { start: from, end: from, doing: "home", place: home, fixed: false };
  const stay = (s: Stay, start: Hours, end: Hours) =>
    push({ start, end, doing: s.doing, place: s.place, from: null, visit: s.visit ?? null, purchase: s.purchase ?? null, outing: s.outing ?? null, other: s.other ?? null });

  let since = from;
  const goTo = (next: Stay) => {
    if (next.place === here.place) {
      const at = Math.max(since, here.fixed && !next.fixed ? Math.min(here.end, next.start) : next.start);
      stay(here, since, at);
      since = at;
      here = next;
      return;
    }
    const natural = Math.min(longest, journeyTime(map.route(here.place, next.place)));
    // Leave in time, but not before the last appointment ends or before the reason to go exists.
    const free = Math.max(here.fixed ? here.end : since, next.notBefore ?? -Infinity, since);
    // After an appointment people move on at once instead of waiting at somebody else's door.
    let leave = here.fixed && !next.fixed ? free : Math.max(free, next.start - natural);
    let arrive = next.fixed ? Math.max(next.start, leave + natural / 1.9) : leave + natural;
    const latest = next.fixed ? next.start + (next.end - next.start) * 0.5 : Math.max(next.end - SHORT, next.start + SHORT);
    arrive = Math.min(arrive, latest, here.backBy !== undefined && !next.fixed ? here.backBy : Infinity);
    leave = Math.min(leave, arrive - SHORT);
    leave = Math.max(leave, since);
    arrive = Math.max(arrive, leave + 1e-3);
    stay(here, since, leave);
    push({ start: leave, end: arrive, doing: "travel", place: next.place, from: here.place, ...blank, visit: next.visit ?? null, purchase: next.purchase ?? null, outing: next.outing ?? null, other: next.other ?? null });
    since = arrive;
    here = next;
  };
  const time = (a: PlaceId, b: PlaceId) => Math.min(longest, journeyTime(map.route(a, b)));
  const atHome = (start: Hours, end: Hours): Stay => ({ start, end, doing: "home", place: home, fixed: false });
  for (const next of stays) {
    // Home in between, when there is time for it.
    if (here.place !== home && here.fixed) {
      const worthIt = here.backBy !== undefined ? next.start - LONGEST_COMMUTE > here.backBy : next.start - here.end > time(here.place, home) + time(home, next.place) + LEAST_STAY;
      if (worthIt) goTo(atHome(here.end, next.start));
    }
    goTo(next);
  }
  if (here.place !== home) {
    const end = Math.max(here.end, since);
    here = { ...here, fixed: true, end };
    goTo(atHome(end, to));
  }
  stay(atHome(since, to), since, to);
  return steps;
}

const dayStart = (time: Hours) => Math.floor(time / 24) * 24;

/** When the page first knew of a purchase. Nobody can be shown setting out for it before that. */
export type HeardOf = (purchase: Purchase) => Hours;

/**
 * A shopping trip belongs to the hour of the purchase and the next one, which is as long as the API reports it. Somebody who bought
 * in several shops within the hour is seen in one of them, the one where they spent most: nobody can walk past all of them in time.
 */
function shopping(purchases: readonly Purchase[], day: Hours, map: WorldMap, heard: HeardOf): Stay[] {
  const main = new Map<number, Purchase & { place: string }>();
  for (const p of purchases) {
    if (p.place === null || dayStart(p.tick) !== day || map.place(p.place) === null) continue;
    const other = main.get(p.tick);
    if (!other || Number(p.amount) > Number(other.amount)) main.set(p.tick, p as Purchase & { place: string });
  }
  return [...main.values()].sort((a, b) => a.tick - b.tick).map((purchase): Stay => (
    { start: purchase.tick + 0.8, end: purchase.tick + 1.2, doing: "shop", place: purchase.place, fixed: true, purchase, notBefore: purchase.tick + Math.min(0.6, Math.max(0.04, heard(purchase) - purchase.tick)), backBy: purchase.tick + 1.97 }));
}

export function residentDay(resident: Resident, purchases: readonly Purchase[], time: Hours, map: WorldMap, heard: HeardOf = (p) => p.tick): Step[] {
  const day = dayStart(time);
  const home = `home:${resident.id}`;
  const work: Stay[] = [];
  const { workplace, shift_start: start, shift_end: end } = resident;
  if (workplace && start !== null && end !== null && map.place(workplace)) {
    // Not everybody is at the door on the stroke of the hour.
    work.push({ start: day + start - 0.12 * trait(resident.id, 1), end: day + end + 0.03 * trait(resident.id, 2), doing: "work", place: workplace, fixed: false });
  }
  return weave(giveWay(work, shopping(purchases, day, map, heard)), home, day, day + 24, map, LONGEST_COMMUTE - 0.12);
}

/** Who receives the other: the one whose company is in the building. Elsewhere the first of the two, as long as both agree. */
function receives(ceo: Ceo, visit: Visit, city: CityState): boolean {
  if (visit.other_ceo_id === null) return false;
  const houses = (id: number) => {
    const property = city.properties.find((p) => `property:${p.id}` === visit.place);
    return property != null && property.company_id === id;
  };
  const other = city.ceos.find((c) => c.id === visit.other_ceo_id);
  const [mine, theirs] = [houses(ceo.company_id), other !== undefined && houses(other.company_id)];
  return mine === theirs ? ceo.id < visit.other_ceo_id : mine;
}

/** The visits of a CEO without overlaps. A meeting is in the diary of both; a diary that lacks it is completed from the other's. */
function appointments(ceo: Ceo, city: CityState, day: Hours, map: WorldMap): Stay[] {
  const usable = (v: Visit) => v.status !== "cancelled" && v.start_tick >= day && v.end_tick <= day + 24 && map.place(v.place) !== null;
  const own = ceo.visits.filter(usable).map((visit): Stay => (
    { start: visit.start_tick, end: visit.end_tick, doing: receives(ceo, visit, city) ? "host" : "visit", place: visit.place, fixed: true, visit, other: visit.other_ceo_id }));
  const guests = city.ceos.filter((c) => c.id !== ceo.id).flatMap((guest) => guest.visits.filter((v) => v.other_ceo_id === ceo.id && usable(v) && !ceo.visits.some((o) => o.id === v.id)).map((visit): Stay => (
    { start: visit.start_tick, end: visit.end_tick, doing: receives(guest, visit, city) ? "visit" : "host", place: visit.place, fixed: true, visit, other: guest.id })));
  const kept: Stay[] = [];
  for (const stay of [...own, ...guests]) {
    if (kept.every((k) => k.end <= stay.start || k.start >= stay.end)) kept.push(stay);
  }
  return kept.sort((a, b) => a.start - b.start);
}

/** What the CEO planned for this day outside office hours. The plan of a day is made in the last hour of the day before. */
export function outingsOf(ceo: Ceo, time: Hours): readonly Outing[] {
  return ceo.mind && ceo.mind.day * 24 === dayStart(time) ? ceo.mind.today : [];
}

function leisure(outings: readonly Outing[], ceo: Ceo, city: CityState, day: Hours, map: WorldMap, taken: readonly Stay[]): Stay[] {
  const home = `home:ceo:${ceo.id}`;
  return outings.map((outing): Stay => {
    const other = city.ceos.find((c) => outing.with_company_id !== null && c.company_id === outing.with_company_id)?.id ?? null;
    const doing = outing.place === home ? "home" : outing.place.startsWith("property:") ? "work" : "leisure";
    return { start: day + outing.start_hour, end: day + outing.end_hour, doing, place: outing.place, fixed: true, outing, other };
  }).filter((o) => map.place(o.place) !== null && taken.every((t) => t.end <= o.start || t.start >= o.end));
}

export function ceoDay(ceo: Ceo, city: CityState, time: Hours, map: WorldMap, outings = outingsOf(ceo, time)): Step[] {
  const day = dayStart(time);
  const company = city.companies.find((c) => c.id === ceo.company_id);
  const office = company?.home_property_id && company.status !== "bankrupt" && company.status !== "acquired" ? `property:${company.home_property_id}` : null;
  const work: Stay[] = office && map.place(office)
    ? [{ start: day + 7.6 + trait(ceo.id, 3), end: day + 17.7 + 1.6 * trait(ceo.id, 4), doing: "work", place: office, fixed: false }]
    : [];
  const visits = appointments(ceo, city, day, map);
  const fixed = [...visits, ...leisure(outings, ceo, city, day, map, visits)].sort((a, b) => a.start - b.start);
  return weave(giveWay(work, fixed), `home:ceo:${ceo.id}`, day, day + 24, map, 3);
}

export function stepAt(steps: readonly Step[], time: Hours): Step | null {
  let low = 0;
  let high = steps.length - 1;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (steps[middle]!.end > time) high = middle;
    else low = middle + 1;
  }
  return steps[low] ?? null;
}

const measured = new WeakMap<Leg, number[]>();
function distances(leg: Leg): number[] {
  let known = measured.get(leg);
  if (!known) {
    let sum = 0;
    known = leg.points.map((p, i) => (i === 0 ? 0 : (sum += Math.hypot(p[0] - leg.points[i - 1]![0], p[1] - leg.points[i - 1]![1]))));
    measured.set(leg, known);
  }
  return known;
}

export interface OnTheWay {
  x: number;
  z: number;
  heading: number;
  mode: Leg["mode"];
}

/** The point on a route after a share of the time, from 0 to 1. */
export function along(route: Route, share: number, out: OnTheWay): OnTheWay {
  let left = Math.min(1, Math.max(0, share)) * effort(route);
  for (const [i, leg] of route.legs.entries()) {
    const cost = leg.mode === "ride" ? leg.length / RIDE : leg.length;
    if (left > cost && i < route.legs.length - 1) {
      left -= cost;
      continue;
    }
    const way = distances(leg);
    const at = cost > 0 ? Math.min(1, left / cost) * way.at(-1)! : 0;
    let n = way.findIndex((d) => d >= at);
    n = Math.max(1, n < 0 ? way.length - 1 : n);
    const [a, b] = [leg.points[n - 1] as Point, (leg.points[n] ?? leg.points[n - 1]) as Point];
    const span = way[n]! - way[n - 1]!;
    const t = span > 0 ? (at - way[n - 1]!) / span : 0;
    out.x = a[0] + (b[0] - a[0]) * t;
    out.z = a[1] + (b[1] - a[1]) * t;
    if (span > 0) out.heading = Math.atan2(b[0] - a[0], b[1] - a[1]);
    out.mode = leg.mode;
    return out;
  }
  return out;
}
