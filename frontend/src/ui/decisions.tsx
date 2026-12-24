import type { Schema } from "../api/client.ts";
import { count, decimal, duration, hour, usd, words } from "../lib/format.ts";
import { CeoLink, CompanyLink, Source, Status } from "./bits.tsx";

const list = (value: object | null) => (Array.isArray(value) ? value.map(String).join("; ") : JSON.stringify(value));

/** Writes an action's parameters as short text. Everything in them was written by an agent, so it is only ever text. */
export function describe({ parameters, names }: Pick<Schema<"ActionOut">, "parameters" | "names">): string {
  return Object.entries(parameters)
    .map(([key, value]): [string, unknown] => (names[key] === undefined ? [key, value] : [key.replace(/_id$/, ""), names[key]]))
    .filter(([key, value]) => key !== "type" && value !== null && value !== "" && !(Array.isArray(value) && value.length === 0))
    .map(([key, value]) => `${words(key).toLowerCase()}: ${(typeof value === "object" ? list(value) : String(value)).replace(/\.$/, "")}`)
    .join(", ");
}

/** Why an action is still pending: talks take effect only when the visit ends. */
export function waiting({ status, visit }: Pick<Schema<"ActionOut">, "status" | "visit">): string | null {
  if (status !== "pending" || !visit) return null;
  const end = hour(visit.end_tick % 24);
  return visit.status === "under_way" ? `The visit is going on now. It is decided when it ends at ${end}.` : `The visit starts at ${hour(visit.start_tick % 24)}. It is decided when it ends at ${end}.`;
}

type DecisionOut = Schema<"DecisionOut">;

/** Who decided, in a sentence. A stand-in is never presented as a real model. */
export function origin({ source, model, usage }: Pick<DecisionOut, "source" | "model" | "usage">): string {
  if (source === "ai") return `Decided by ${usage?.model ?? model} through the ${words(usage?.provider ?? "AI")} API.`;
  if (source === "mock") return "Decided by the offline rules, not by an AI model.";
  if (source === "cached") return "No new AI request: this CEO keeps to its last real AI decision.";
  return usage ? `${words(usage.provider)} (${usage.model}) gave no usable answer, so the configured fallback applied.` : "No AI request was made, so the configured fallback applied.";
}

function Usage({ decision: { source, usage, latency_ms } }: { decision: DecisionOut }) {
  if (!usage) return <>{source === "cached" ? "" : `Processing time ${duration(latency_ms)}. `}Tokens and API cost: not applicable.</>;
  const measured = usage.requests > usage.assumed_requests;
  return (
    <>
      {count(usage.requests)} {usage.requests === 1 ? "request" : "requests"}
      {usage.failed > 0 && `, ${count(usage.failed)} failed`}, processing time {duration(usage.latency_ms)}.{" "}
      {measured && `Tokens: ${count(usage.input_tokens)} in, ${count(usage.output_tokens)} out. Estimated cost ${usd(usage.cost_usd)}. `}
      {usage.assumed_requests > 0 && `No usage reported for ${count(usage.assumed_requests)}; up to ${count(usage.assumed_tokens)} tokens and ${usd(usage.assumed_cost_usd)} assumed for the budget.`}
    </>
  );
}

/** One day's decision by a CEO: what they wanted, why, and what the engine did with each action. */
export function Decision({ decision, showCeo = false }: { decision: DecisionOut; showCeo?: boolean }) {
  return (
    <article className="py-4 first:pt-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h3 className="font-semibold">
          Day {decision.day}: {words(decision.decision_type)}
        </h3>
        <span className="flex gap-4 text-sm">
          <Source value={decision.source} />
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
      {decision.error && <p className="mt-1 max-w-prose text-down">Reason: {decision.error}</p>}
      {decision.actions.length > 0 && (
        <ul className="mt-3 divide-y divide-line border-y border-line text-sm">
          {decision.actions.map((action) => (
            <li key={action.position} className="grid gap-x-4 gap-y-0.5 py-1.5 sm:grid-cols-[6rem_1fr]">
              <Status value={action.status} />
              <div className="min-w-0 wrap-break-word">
                <span className="font-medium">{words(action.type)}</span> <span className="text-muted">{describe(action)}</span>
                {(action.detail || waiting(action)) && <p className="text-muted">{action.detail || waiting(action)}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
      <p className="narrow mt-2 text-sm text-muted">
        Risk {decision.risk_assessment || "not stated"}. {origin(decision)} <Usage decision={decision} />
      </p>
    </article>
  );
}
