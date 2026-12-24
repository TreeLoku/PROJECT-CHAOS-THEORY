/** Money arrives as a decimal string. It becomes a number only here, for display. */
export type Money = string | number;

const plain = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const compact = new Intl.NumberFormat("en-GB", { notation: "compact", maximumFractionDigits: 1 });
const MINUS = "\u2212";
export const NONE = "\u2013";

const minus = (text: string) => text.replace("-", MINUS);
/** The sign goes directly before the amount and the minus before the sign: −€1,234. */
const euro = (text: string) => (text.startsWith("-") ? `${MINUS}€${text.slice(1)}` : `€${text}`);
const known = (value: unknown): value is Money => value !== null && value !== undefined && Number.isFinite(Number(value));

/** Whole euros, or compact from a million up. */
export function euros(value: Money | null | undefined): string {
  if (!known(value)) return NONE;
  const n = Number(value);
  // `+ 0` turns -0 into 0, so a rounded loss of a few cents does not read as "-0".
  return euro(Math.abs(n) >= 1e6 ? compact.format(n).toUpperCase() : plain.format(Math.round(n) + 0));
}

/** Prices and wages, to the cent. */
export function price(value: Money | null | undefined): string {
  return known(value) ? euro(cents.format(Number(value))) : NONE;
}

export function count(value: number | null | undefined): string {
  return known(value) ? minus(plain.format(value)) : NONE;
}

const short = (value: number) =>
  Math.abs(value) >= 10_000 ? compact.format(value).toUpperCase() : new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 }).format(value);

/** Chart axes. */
export const axis = (value: number): string => minus(short(value));
export const euroAxis = (value: number): string => euro(short(value));

/** A ratio as a percentage: 0.123 is 12.3%. */
export function percent(value: number | null | undefined, digits = 1): string {
  return known(value) ? minus(`${(Number(value) * 100).toFixed(digits)}%`) : NONE;
}

/** Same, with an explicit sign for changes. */
export function change(value: number | null | undefined, digits = 1): string {
  if (!known(value)) return NONE;
  const text = percent(value, digits);
  return Number(value) > 0 ? `+${text}` : text;
}

export function decimal(value: number | null | undefined, digits = 1): string {
  return known(value) ? minus(Number(value).toFixed(digits)) : NONE;
}

/** Processing time. */
export function duration(ms: number | null | undefined): string {
  if (!known(ms)) return NONE;
  if (ms < 1) return "under 1 ms";
  return ms < 1000 ? `${count(Math.round(ms))} ms` : `${decimal(ms / 1000, 1)} s`;
}

/** What the AI provider charges, in real US dollars. Small amounts keep the digits that make them visible. */
export function usd(value: Money): string {
  const n = Number(value);
  if (n > 0 && n < 0.0001) return "under $0.0001";
  return `$${n.toFixed(n > 0 && n < 1 ? 4 : 2)}`;
}

export function hour(h: number): string {
  return `${String(h).padStart(2, "0")}:00`;
}

/** Identifiers from the engine ("co_marketing") as words ("Co marketing"). */
export function words(identifier: string): string {
  const text = identifier.replaceAll("_", " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Growth and inflation compare with seven days earlier. Before day 8 the API stores a zero in their place. */
export const weekly = (day: number, value: number): number | null => (day > 7 ? value : null);

/** Relative change, or null when there is no base to compare with. */
export function relative(now: Money | null | undefined, before: Money | null | undefined): number | null {
  if (!known(now) || !known(before) || Number(before) === 0) return null;
  return (Number(now) - Number(before)) / Math.abs(Number(before));
}
