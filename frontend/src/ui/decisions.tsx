import type { Schema } from "../api/client.ts";
import { decimal, words } from "../lib/format.ts";
import { CeoLink, CompanyLink, Status } from "./bits.tsx";

const list = (value: object | null) => (Array.isArray(value) ? value.map(String).join("; ") : JSON.stringify(value));

/** Writes an action's parameters as short text. Everything in them was written by an agent, so it is only ever text. */
export function describe({ parameters, names }: Pick<Schema<"ActionOut">, "parameters" | "names">): string {
  return Object.entries(parameters)
    .map(([key, value]): [string, unknown] => (names[key] === undefined ? [key, value] : [key.replace(/_id$/, ""), names[key]]))
    .filter(([key, value]) => key !== "type" && value !== null && value !== "" && !(Array.isArray(value) && value.length === 0))
    .map(([key, value]) => `${words(key).toLowerCase()}: ${(typeof value === "object" ? list(value) : String(value)).replace(/\.$/, "")}`)
    .join(", ");
}

function duration(milliseconds: number): string {
  return milliseconds < 100 ? `${milliseconds < 1 ? "under 1" : milliseconds} ms` : `${decimal(milliseconds / 1000, 1)} s`;
}

/** One day's decision by a CEO: what they wanted, why, and what the engine did with each action. */
export function Decision({ decision, showCeo = false }: { decision: Schema<"DecisionOut">; showCeo?: boolean }) {
  return (
    <article className="py-4 first:pt-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h3 className="font-semibold">
          Day {decision.day}: {words(decision.decision_type)}
        </h3>
        <span className="text-sm">
          <Status value={decision.status} />
        </span>
      </div>
      {showCeo && (
        <p className="text-sm">
          <CeoLink ceo={decision.ceo} />, <CompanyLink company={decision.company} />
        </p>
      )}
      <p className="mt-1 max-w-prose">{decision.reasoning_summary}</p>
      {decision.expected_outcome && <p className="mt-1 max-w-prose text-muted">Expected: {decision.expected_outcome}</p>}
      {decision.outcome_summary && (
        <p className="mt-1 max-w-prose text-muted">
          Result: {decision.outcome_summary}
          {decision.outcome_score !== null && ` (score ${decimal(decision.outcome_score, 2)})`}
        </p>
      )}
      {decision.error && <p className="mt-1 max-w-prose text-down">{decision.error}</p>}
      {decision.actions.length > 0 && (
        <ul className="mt-3 divide-y divide-line border-y border-line text-sm">
          {decision.actions.map((action) => (
            <li key={action.position} className="grid gap-x-4 gap-y-0.5 py-1.5 sm:grid-cols-[6rem_1fr]">
              <Status value={action.status} />
              <div className="min-w-0 wrap-break-word">
                <span className="font-medium">{words(action.type)}</span> <span className="text-muted">{describe(action)}</span>
                {action.detail && <p className="text-muted">{action.detail}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <p className="narrow mt-2 text-sm text-muted">
        Risk {decision.risk_assessment || "not stated"}. Decided by {decision.model || decision.provider}
        {decision.used_fallback && " as a fallback"} in {duration(decision.latency_ms)}.
      </p>
    </article>
  );
}
