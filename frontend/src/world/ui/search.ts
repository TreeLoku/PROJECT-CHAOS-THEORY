import { words } from "../../lib/format.ts";
import type { PlaceId } from "../contract.ts";
import type { CityState } from "../data.ts";
import { regionName } from "./facts.ts";

export type Target =
  | { type: "ceo" | "company" | "district"; id: number }
  | { type: "place"; id: PlaceId };

export interface Entry {
  key: string;
  label: string;
  detail: string;
  target: Target;
}

/** Everything that can be found. Residents are left out on purpose: the city is not a register of persons. */
export function searchIndex(state: CityState): Entry[] {
  const entry = (label: string, detail: string, target: Target): Entry => ({ key: `${target.type}:${target.id}`, label, detail, target });
  const place = (id: PlaceId, label: string, detail: string) => entry(label, detail, { type: "place", id });
  const company = new Map(state.companies.map((c) => [c.id, c]));
  return [
    ...state.ceos.map((c) => entry(c.name, `CEO of ${company.get(c.company_id)?.name ?? "no company"}`, { type: "ceo", id: c.id })),
    ...state.companies.map((c) => entry(c.name, `Company run by ${c.ceo_name}`, { type: "company", id: c.id })),
    ...state.regions.map((r) => entry(r.name, `District, ${r.city}`, { type: "district", id: r.id })),
    ...state.suppliers.map((s) => place(`supplier:${s.id}`, s.name, `Supplier, ${s.resource}`)),
    place("bank", "Bank of Novara", "Institution"),
    place("city_hall", "City hall", "Government of Novara"),
    ...state.regions.map((r) => place(`arcade:${r.id}`, `Arcade, ${r.name}`, "Established brands")),
    ...state.properties.map((p) => {
      const tenant = p.company_id === null ? undefined : company.get(p.company_id);
      return place(`property:${p.id}`, p.name, `${tenant?.name ?? `Vacant ${words(p.kind).toLowerCase()}`}, ${regionName(state, p.region_id)}`);
    }),
  ];
}

const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** Names that start with the words typed come first, then names with a word that does, then anything that contains them. */
export function find(index: readonly Entry[], query: string, limit = 8): Entry[] {
  const wanted = plain(query.trim());
  if (!wanted) return [];
  const rank = ({ label, detail }: Entry) => {
    const name = plain(label);
    if (name.startsWith(wanted)) return 0;
    if (name.includes(` ${wanted}`)) return 1;
    if (name.includes(wanted)) return 2;
    return plain(detail).includes(wanted) ? 3 : 4;
  };
  return index.map((entry) => ({ entry, rank: rank(entry) })).filter((r) => r.rank < 4)
    .sort((a, b) => a.rank - b.rank).slice(0, limit).map((r) => r.entry);
}
