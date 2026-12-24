import { useState } from "react";
import type { Schema } from "../api/client.ts";
import { useApi } from "../api/hooks.ts";
import { count, decimal, NONE, percent, words } from "../lib/format.ts";
import { CeoLink, Choice, CompanyLink, Status } from "../ui/bits.tsx";
import { Shares } from "../ui/charts.tsx";
import { Decision } from "../ui/decisions.tsx";
import { Button, Empty, Facts, Figures, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

type Activity = Schema<"AgentActivityOut">;
type Agent = Schema<"AgentOut">;

const CLOCK = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function duration(ms: number | null): string {
  if (ms === null) return NONE;
  if (ms < 1) return "Under 1 ms";
  return ms < 1000 ? `${count(ms)} ms` : `${decimal(ms / 1000, 1)} s`;
}

const usd = (value: string | number) => `$${decimal(Number(value), 2)}`;

const COLUMNS: Column<Agent>[] = [
  { header: "Agent", cell: (a) => (a.ceo_id === null ? a.name : <CeoLink ceo={{ id: a.ceo_id, name: a.name }} />), sort: (a) => a.name, className: "whitespace-nowrap" },
  { header: "Company", cell: (a) => (a.company ? <CompanyLink company={a.company} /> : NONE), sort: (a) => a.company?.name, className: "whitespace-nowrap" },
  { header: "Now", cell: (a) => <Status value={a.status} />, sort: (a) => a.status },
  { header: "Since", cell: (a) => (a.status_since ? CLOCK.format(new Date(a.status_since)) : NONE), sort: (a) => a.status_since, className: "whitespace-nowrap tabular-nums" },
  { header: "Last decision", cell: (a) => (a.last_decision_day === null ? NONE : `Day ${a.last_decision_day}`), sort: (a) => a.last_decision_day, numeric: true },
  { header: "Processing time", cell: (a) => duration(a.last_latency_ms), sort: (a) => a.last_latency_ms, numeric: true },
  { header: "Result", cell: (a) => (a.last_decision_status ? <Status value={a.last_decision_status} /> : NONE), sort: (a) => a.last_decision_status },
];

function Headline({ activity }: { activity: Activity }) {
  const { executed = 0, rejected = 0, failed = 0, pending = 0 } = activity.actions_by_status;
  const total = executed + rejected + failed + pending;
  const thinking = activity.agents.filter((a) => a.status === "thinking").length;
  const decisions = Object.values(activity.decisions_by_status).reduce((sum, n) => sum + n, 0);
  return (
    <Figures
      columns="grid-cols-2 md:grid-cols-3 xl:grid-cols-6"
      items={[
        { label: "Agents thinking now", value: count(thinking), detail: `of ${activity.agents.length}` },
        { label: "Pending decisions", value: count(activity.decisions_by_status.pending ?? 0), detail: `of ${count(decisions)} in total` },
        { label: "Actions executed", value: count(executed), detail: total ? `${percent(executed / total)} of ${count(total)}` : "none yet" },
        { label: "Actions failed", value: count(failed), detail: "allowed, but did not succeed" },
        { label: "Actions rejected", value: count(rejected), detail: "invalid or not allowed" },
        { label: "Actions pending", value: count(pending), detail: "waiting to be carried out" },
      ]}
    />
  );
}

function ProviderUse({ activity }: { activity: Activity }) {
  const { usage, tokens_today, daily_token_budget, cost_total_usd, total_cost_budget_usd } = activity;
  const offline = usage.length > 0 && usage.every((u) => u.provider === "mock");
  return (
    <Pane title="Models and budget" note={offline ? "All calls so far went to the offline strategist, which is free and uses no tokens." : undefined}>
      <Shares
        label="Budget used"
        items={[
          {
            key: "tokens", name: `Tokens today, ${count(tokens_today)} of ${count(daily_token_budget)}`,
            share: daily_token_budget ? tokens_today / daily_token_budget : 0,
          },
          {
            key: "cost", name: `Total cost, ${usd(cost_total_usd)} of ${usd(total_cost_budget_usd)}`,
            share: total_cost_budget_usd ? Number(cost_total_usd) / total_cost_budget_usd : 0,
          },
        ]}
      />
      {usage.length === 0 && <Empty>No model has been called yet.</Empty>}
      {usage.map((u) => (
        <section key={`${u.provider} ${u.model} ${u.category}`} className="mt-5">
          <h3 className="font-semibold wrap-break-word">{u.model}</h3>
          <p className="text-sm text-muted">
            {words(u.provider)} provider, used for {u.category === "ceo" ? "CEO decisions" : words(u.category).toLowerCase()}
          </p>
          <Facts
            items={[
              ["Calls", count(u.calls)],
              ["Failed calls", <span key="failures" className={u.failures ? "text-down" : undefined}>{count(u.failures)}</span>],
              ["Tokens in", count(u.input_tokens)],
              ["Tokens out", count(u.output_tokens)],
              ["Cost", usd(u.cost_usd)],
              ["Average time", duration(u.average_latency_ms)],
            ]}
          />
        </section>
      ))}
      <div className="mt-5 border-t border-line">
        <Facts items={[["Decisions made by the fallback", count(activity.fallback_decisions)]]} />
      </div>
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
