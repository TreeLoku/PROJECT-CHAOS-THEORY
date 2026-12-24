/** What each building shows, taken from the simulation. A building is redrawn only when its tenant changes in a visible way. */
import { signature } from "../contract.ts";
import type { CityState } from "../data.ts";
import { NOBODY, type Tenant } from "./buildings.ts";

/** Value of a company at which its headquarters gains flags, then more flags, then a floor. */
const PROSPERITY = [15_000, 30_000, 60_000] as const;
export const prosperityOf = (valuation: string): number => PROSPERITY.filter((limit) => Number(valuation) >= limit).length;

/** Shelves fill in four steps; sixty units fill them completely. */
export const shelvesOf = (units: number): number => (units <= 0 ? 0 : Math.min(1, Math.ceil((units / 60) * 4) / 4));

export function tenantsOf(city: CityState): Map<string, Tenant> {
  const companies = new Map(city.companies.map((c) => [c.id, c]));
  const tenants = new Map<string, Tenant>();
  for (const p of city.properties) {
    const company = p.company_id === null ? undefined : companies.get(p.company_id);
    tenants.set(`property:${p.id}`, company
      ? {
          colour: signature(company.ceo_name), label: company.name, vacant: false, stock: shelvesOf(company.stock_units),
          market: company.focus_market?.key ?? null, prosperity: prosperityOf(company.valuation), distressed: company.status === "distressed", closed: null,
        }
      : { ...NOBODY, vacant: true, closed: p.last_company?.name ?? null });
  }
  for (const s of city.suppliers) tenants.set(`supplier:${s.id}`, { ...NOBODY, label: s.name });
  return tenants;
}
