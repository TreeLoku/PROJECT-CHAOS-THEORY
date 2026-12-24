import type { Schema } from "../api/client.ts";

export type Mind = Schema<"Mind">;
type Outing = Schema<"Outing">;

const ALONE: Record<Outing["activity"], string> = {
  sleep_in: "Sleeps in", papers: "Reads the papers", run: "Goes for a run", workout: "Works out", coffee: "Has a coffee", early_start: "Starts early",
  early_night: "Goes to bed early", hobby: "Spends time on a hobby", read: "Reads a book", walk: "Goes for a walk", dinner: "Goes out for dinner",
  drinks: "Goes out for drinks", show: "Goes to a show", party: "Goes to a party", work_late: "Works late",
};

const nameOf = (mind: Mind, companyId: number) => mind.feelings.find((f) => f.company_id === companyId)?.ceo;

export function outing(mind: Mind, plan: Outing): string {
  const other = plan.with_company_id === null ? undefined : nameOf(mind, plan.with_company_id);
  return ALONE[plan.activity] + (other ? ` with ${other}` : "");
}

/** The people a CEO feels most about, best first. */
export function closest(mind: Mind, most = 5): Mind["feelings"] {
  return mind.feelings
    .filter((f) => f.label !== "neutral")
    .toSorted((a, b) => Math.abs(b.feeling) - Math.abs(a.feeling)).slice(0, most)
    .toSorted((a, b) => b.feeling - a.feeling);
}

export function Thoughts({ mind }: { mind: Mind }) {
  return <ul className="space-y-1">{mind.thoughts.map((thought) => <li key={thought}>“{thought}”</li>)}</ul>;
}
