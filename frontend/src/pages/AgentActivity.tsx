import { useState, type ReactNode } from "react";
import type { Schema } from "../api/client.ts";
import { useApi } from "../api/hooks.ts";
import { count, duration, NONE, percent, usd, words } from "../lib/format.ts";
import { CeoLink, Choice, CompanyLink, Source, Status } from "../ui/bits.tsx";
import { Shares } from "../ui/charts.tsx";
import { Decision } from "../ui/decisions.tsx";
import { Button, Empty, Facts, Figures, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

type Activity = Schema<"AgentActivityOut">;
type Agent = Schema<"AgentOut">;

const CLOCK = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

const COLUMNS: Column<Agent>[] = [
  { header: "Agent", cell: (a) => (a.ceo_id === null ? a.name : <CeoLink ceo={{ id: a.ceo_id, name: a.name }} />), sort: (a) => a.name, className: "whitespace-nowrap" },
  { header: "Company", cell: (a) => (a.company ? <CompanyLink company={a.company} /> : NONE), sort: (a) => a.company?.name, className: "whitespace-nowrap" },
  { header: "Now", cell: (a) => <Status value={a.status} />, sort: (a) => a.status },
  { header: "Since", cell: (a) => (a.status_since ? CLOCK.format(new Date(a.status_since)) : NONE), sort: (a) => a.status_since, className: "whitespace-nowrap tabular-nums" },
  { header: "Last decision", cell: (a) => (a.last_decision_day === null ? NONE : `Day ${a.last_decision_day}`), sort: (a) => a.last_decision_day, numeric: true },
  { header: "Decided by", cell: (a) => (a.last_decision_source ? <Source value={a.last_decision_source} /> : NONE), sort: (a) => a.last_decision_source },
  { header: "Processing time", cell: (a) => duration(a.last_latency_ms), sort: (a) => a.last_latency_ms, numeric: true },
  { header: "Result", cell: (a) => (a.last_decision_status ? <Status value={a.last_decision_status} /> : NONE), sort: (a) => a.last_decision_status },
];

/** Who takes the decisions now. Shown above everything else, so that a stand-in is never mistaken for a real model. */
export function modeText(ai: Activity["ai"]): { title: string; text: string } {
  const standIn = ai.fallback === "hold" ? "CEOs without an answer change nothing that day." : "The offline rules decide for CEOs without an answer.";
  switch (ai.mode) {
    case "mock":
      return {
        title: "Offline mode: the CEOs follow rules. No real AI is active.",
        text: "Each CEO has their own character, memory and strategy, and a fixed set of rules turns those into decisions. This is free and uses no tokens.",
      };
    case "no_key":
      return { title: "Real AI is configured, but no key is set.", text: `Set CHAOS_ANTHROPIC_API_KEY and restart. ${standIn}` };
    case "budget_reached":
      return { title: "The AI budget is reached.", text: `No new requests are made until there is budget again. ${standIn}` };
    case "failing":
      return { title: "Real AI is configured, but its requests fail.", text: `Last error: ${ai.last_error ?? "unknown"}. ${standIn}` };
    case "waiting":
      return { title: "Real AI is configured, but has not been used yet.", text: `${ai.model} is asked when the CEOs next decide, at 06:00 virtual time.` };
    case "active":
      return {
        title: `Real AI is active: ${ai.model}.`,
        text: ai.think_every_days === 1 ? "Every CEO asks it for a new decision each virtual day." : `Every CEO asks it for a new decision once per ${ai.think_every_days} virtual days, and keeps to that decision in between.`,
      };
  }
}

function Mode({ ai }: { ai: Activity["ai"] }) {
  const { title, text } = modeText(ai);
  const tone = ai.mode === "active" ? "bg-up" : ai.mode === "mock" || ai.mode === "waiting" ? "bg-line-strong" : "bg-warn";
  return (
    <p role="status" className="flex items-baseline gap-2.5 border-t border-line bg-raised px-4 py-3 md:px-6">
      <span aria-hidden className={`size-2 shrink-0 ${tone}`} />
      <span className="max-w-4xl"><strong>{title}</strong> {text}</span>
    </p>
  );
}

function Headline({ activity }: { activity: Activity }) {
  const { decisions_by_source: by, total, decisions_by_status } = activity;
  const { executed = 0, rejected = 0, failed = 0, pending = 0 } = activity.actions_by_status;
  const actions = executed + rejected + failed + pending;
  const decisions = Object.values(by).reduce((sum, n) => sum + n, 0);
  const thinking = activity.agents.filter((a) => a.status === "thinking").length;
  return (
    <Figures
      columns="grid-cols-2 lg:grid-cols-5"
      items={[
        { label: "Real AI decisions", value: count(by.ai), detail: decisions ? `${percent((by.ai ?? 0) / decisions)} of ${count(decisions)}` : "none yet" },
        { label: "Mock decisions", value: count(by.mock), detail: "rule-based and free" },
        { label: "Cached decisions", value: count(by.cached), detail: "kept to the last real AI decision" },
        { label: "Fallback decisions", value: count(by.fallback), detail: "AI failed or had no budget" },
        { label: "Failed AI requests", value: <span className={total.failed ? "text-down" : undefined}>{count(total.failed)}</span>, detail: `of ${count(total.requests)} requests` },
        { label: "Pending decisions", value: count(decisions_by_status.pending ?? 0), detail: `${count(thinking)} of ${activity.agents.length} agents thinking now` },
        { label: "Actions executed", value: count(executed), detail: actions ? `${percent(executed / actions)} of ${count(actions)}` : "none yet" },
        { label: "Actions failed", value: count(failed), detail: "allowed, but did not succeed" },
        { label: "Actions rejected", value: count(rejected), detail: "invalid or not allowed" },
        { label: "Actions pending", value: count(pending), detail: "waiting for a visit or their turn" },
      ]}
    />
  );
}

function usageFacts(u: Schema<"AiUsage">): [string, ReactNode][] {
  return [
    ["Requests", count(u.requests)],
    ["Failed requests", <span key="failed" className={u.failed ? "text-down" : undefined}>{count(u.failed)}</span>],
    ["Tokens in", count(u.input_tokens)],
    ["Of which read from cache", count(u.cache_read_tokens)],
    ["Tokens out", count(u.output_tokens)],
    ["Estimated cost", usd(u.cost_usd)],
    ["Average time per request", duration(u.requests ? u.latency_ms / u.requests : null)],
  ];
}

function ProviderUse({ activity }: { activity: Activity }) {
  const { usage, total, tokens_today, daily_token_budget, total_cost_budget_usd } = activity;
  const spent = Number(total.cost_usd) + Number(total.assumed_cost_usd);
  return (
    <Pane title="AI use and budget" note="Tokens as reported by the provider, cost at its list prices in US dollars.">
      {(usage.length > 0 || activity.ai.mode !== "mock") && (
        <Shares
          label="Budget used"
          items={[
            {
              key: "tokens", name: `Tokens today, ${count(tokens_today)} of ${count(daily_token_budget)}`,
              share: daily_token_budget ? tokens_today / daily_token_budget : 0,
            },
            {
              key: "cost", name: `Total cost, ${usd(spent)} of ${usd(total_cost_budget_usd)}`,
              share: total_cost_budget_usd ? spent / total_cost_budget_usd : 0,
            },
          ]}
        />
      )}
      {total.assumed_requests > 0 && (
        <p className="mt-3 text-sm text-muted">
          The budget includes an assumed {count(total.assumed_tokens)} tokens and {usd(total.assumed_cost_usd)} for {count(total.assumed_requests)}{" "}
          {total.assumed_requests === 1 ? "request" : "requests"} that ended without reported usage. The figures below leave them out.
        </p>
      )}
      {usage.length === 0 && <div className="mt-4"><Empty>No real AI model has been called in this world, so token use and API cost are not applicable.</Empty></div>}
      {usage.map((u) => (
        <section key={`${u.provider} ${u.model} ${u.category}`} className="mt-5">
          <h3 className="font-semibold wrap-break-word">{u.model}</h3>
          <p className="text-sm text-muted">
            {words(u.provider)}, used for {u.category === "ceo" ? "CEO decisions" : words(u.category).toLowerCase()}
          </p>
          <Facts items={usageFacts(u)} />
        </section>
      ))}
    </Pane>
  );
}

type Filter = "all" | "problems";
const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "problems", label: "With rejected or failed actions" },
];
const STEP = 10;

const hasProblem = (d: Schema<"DecisionOut">) => d.status === "failed" || d.actions.some((a) => a.status === "rejected" || a.status === "failed");

function RecentDecisions({ decisions, filter, onFilter }: { decisions: Schema<"DecisionOut">[]; filter: Filter; onFilter: (filter: Filter) => void }) {
  const [shown, setShown] = useState(STEP);
  const items = filter === "all" ? decisions : decisions.filter(hasProblem);
  return (
    <Pane
      title="Recent decisions"
      note={filter === "problems" ? `${items.length} of the last ${decisions.length} decisions.` : undefined}
      actions={<Choice label="Decisions to show" value={filter} options={FILTERS} onChange={(next) => { onFilter(next); setShown(STEP); }} />}
    >
      {items.length === 0 && (
        <Empty>{decisions.length ? "None of these decisions had a rejected or failed action." : "No decisions yet. Each CEO decides once per virtual day."}</Empty>
      )}
      <div className="grid grid-cols-1 gap-x-12 xl:grid-cols-2">
        {items.slice(0, shown).map((d) => (
          <div key={d.id} className="min-w-0 border-t border-line-strong pt-4">
            <Decision decision={d} showCeo />
          </div>
        ))}
      </div>
      {items.length > shown && <Button onClick={() => setShown(shown + STEP)}>Show more</Button>}
    </Pane>
  );
}

export function AgentActivity() {
  const [filter, setFilter] = useState<Filter>("all");
  // Problems are rare, so finding a useful number of them takes a longer list.
  const query = useApi<Activity>("hour", "/agents/activity", { limit: filter === "all" ? 30 : 100 });
  return (
    <Page title="Agent activity">
      <Loaded query={query}>
        {(activity) => (
          <>
            <Mode ai={activity.ai} />
            <div className="border-t border-line"><Headline activity={activity} /></div>
            <Panes columns="xl:grid-cols-[1fr_26rem]">
              <Pane title="Agents" flush>
                <Table label="Agents" rows={activity.agents} columns={COLUMNS} rowKey={(a) => a.id} />
              </Pane>
              <ProviderUse activity={activity} />
            </Panes>
            <Panes>
              <RecentDecisions decisions={activity.recent_decisions} filter={filter} onFilter={setFilter} />
            </Panes>
          </>
        )}
      </Loaded>
    </Page>
  );
}
