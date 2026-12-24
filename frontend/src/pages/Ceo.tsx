import { useState } from "react";
import { useParams } from "react-router";
import { ApiError, type Schema } from "../api/client.ts";
import { useApi, useFeed } from "../api/hooks.ts";
import { count, decimal, euros, hour, words } from "../lib/format.ts";
import { Choice, CompanyLink, Meter, Signed, Status, TextLink, WorldLink } from "../ui/bits.tsx";
import { Decision } from "../ui/decisions.tsx";
import { Button, Empty, Facts, Figures, Loaded, LoadOlder, Page, Pane, Panes } from "../ui/layout.tsx";
import { closest, outing, Thoughts, type Mind } from "../ui/mind.tsx";
import { Score } from "./Ceos.tsx";

type Detail = Schema<"CeoDetail">;

function UnknownCeo() {
  return (
    <Page title="CEO not found" note={<>There is no CEO at this address. <TextLink to="/ceos">See all CEOs</TextLink></>}>
      {null}
    </Page>
  );
}

function Labelled({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="mt-0.5 max-w-prose">{children}</dd>
    </div>
  );
}

function Meters({ items }: { items: { label: string; value: number }[] }) {
  const unit = items.every((item) => item.value <= 1);
  return (
    <ul className="space-y-1.5">
      {items.map((item) => (
        <li key={item.label} className="grid grid-cols-[9.5rem_1fr] items-center gap-3">
          <span className="text-muted">{item.label}</span>
          <Meter label={item.label} value={item.value} max={unit ? 1 : 100} digits={unit ? 2 : 0} />
        </li>
      ))}
    </ul>
  );
}

function Character({ ceo }: { ceo: Detail }) {
  return (
    <Panes columns="xl:grid-cols-[1fr_26rem]">
      <Pane title="Character">
        <p className="mb-4 max-w-prose text-lg">{ceo.personality}</p>
        <dl className="grid gap-x-8 gap-y-3 md:grid-cols-3">
          <Labelled label="Background">{ceo.background}</Labelled>
          <Labelled label="Negotiation style">{ceo.negotiation_style}</Labelled>
          <Labelled label="Ambition">{ceo.ambition}</Labelled>
        </dl>
      </Pane>
      <Pane title="Traits" note="0 to 100. These never change.">
        <Meters
          items={[
            { label: "Risk tolerance", value: ceo.risk_tolerance },
            { label: "Financial discipline", value: ceo.financial_discipline },
            { label: "Competitiveness", value: ceo.competitiveness },
            { label: "Innovation", value: ceo.innovation },
          ]}
        />
      </Pane>
    </Panes>
  );
}

function InnerLife({ mind }: { mind: Mind }) {
  const { goal } = mind;
  const people = closest(mind);
  return (
    <Panes columns="xl:grid-cols-[1fr_26rem]">
      <Pane title={`Feels ${mind.mood}`} note={`After day ${mind.day}. Worked out by built-in rules from what happened, not by an AI model.`}>
        <div className="max-w-prose text-lg"><Thoughts mind={mind} /></div>
        <div className="mt-5 grid gap-x-10 gap-y-5 md:grid-cols-2">
          <div>
            <h3 className="mb-0.5 font-semibold">Personal goal</h3>
            {goal ? (
              <>
                <p>{goal.label}</p>
                <p className="mb-2 text-muted">{goal.why}. Until day {goal.due_day}.</p>
                <Meters items={[{ label: "Progress, %", value: goal.progress * 100 }]} />
              </>
            ) : <Empty>No goal at the moment.</Empty>}
            {mind.past_goals.length > 0 && (
              <ul className="mt-3 space-y-1 text-sm">
                {mind.past_goals.toReversed().map((past) => <li key={`${past.day}${past.label}`}><span className="text-muted">Day {past.day}, {past.result}:</span> {past.label}</li>)}
              </ul>
            )}
          </div>
          <div>
            <h3 className="mb-0.5 font-semibold">Friends and rivals</h3>
            {people.length === 0 && <Empty>No strong feelings about anyone.</Empty>}
            <ul className="divide-y divide-line">
              {people.map((f) => (
                <li key={f.company_id} className="py-1.5">
                  <p className="flex justify-between gap-4"><span>{f.ceo}</span><span className="text-muted">{words(f.label)}</span></p>
                  <p className="text-sm text-muted">{f.why}</p>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Pane>
      <Pane title="State and needs" note="0 to 100. For a need, 100 is satisfied.">
        <Meters
          items={[
            { label: "Energy", value: mind.energy }, { label: "Stress", value: mind.stress }, { label: "Confidence", value: mind.confidence },
            { label: "Security", value: mind.needs.security }, { label: "Status", value: mind.needs.status }, { label: "Company of others", value: mind.needs.company },
            { label: "Something new", value: mind.needs.novelty }, { label: "Good work", value: mind.needs.craft },
          ]}
        />
        {mind.today.length > 0 && (
          <>
            <h3 className="mt-5 mb-0.5 font-semibold">Private time on day {mind.day + 1}</h3>
            <ul className="space-y-1">
              {mind.today.map((plan) => (
                <li key={plan.start_hour}><span className="tabular-nums">{hour(plan.start_hour)}</span> {outing(mind, plan)}. <span className="text-muted">{plan.reason}.</span></li>
              ))}
            </ul>
          </>
        )}
      </Pane>
    </Panes>
  );
}

function Performance({ ceo }: { ceo: Detail }) {
  const { executed = 0, rejected = 0, failed = 0, pending = 0 } = ceo.actions_by_status;
  const { company } = ceo;
  return (
    <Figures
      columns="grid-cols-2 lg:grid-cols-4"
      items={[
        { label: "Average outcome score", value: <Score value={ceo.average_outcome} />, detail: "on a scale of −1 to 1" },
        {
          label: "Decisions", value: count(ceo.decisions),
          detail: ceo.last_decision_day === null ? "none yet" : `last on day ${ceo.last_decision_day}`,
        },
        {
          label: "Actions carried out", value: count(executed),
          detail: `${count(failed)} failed, ${count(rejected)} rejected${pending ? `, ${count(pending)} pending` : ""}`,
        },
        {
          label: "Company profit, all time", value: <Signed value={company.profit_total}>{euros(company.profit_total)}</Signed>,
          detail: company.closed_day === null ? `company valued at ${euros(company.valuation)}` : undefined,
        },
      ]}
    />
  );
}

function Strategy({ companyId, closed }: { companyId: number; closed: boolean }) {
  const company = useApi<Schema<"CompanyDetail">>("hour", `/companies/${companyId}`);
  return (
    <Pane title={closed ? "Last strategy and goals" : "Current strategy and goals"}>
      <Loaded query={company}>
        {({ strategy, goals }) => (
          <>
            {strategy ? <p className="max-w-prose">{strategy}</p> : <Empty>No strategy yet. It is set when the company is founded.</Empty>}
            {goals.length > 0 ? (
              <ul className="mt-3 max-w-prose list-disc space-y-1 pl-4 marker:text-muted">
                {goals.map((goal, i) => <li key={i}>{typeof goal === "string" ? goal : JSON.stringify(goal)}</li>)}
              </ul>
            ) : (
              <Empty>No goals set.</Empty>
            )}
          </>
        )}
      </Loaded>
    </Pane>
  );
}

const isNumber = (entry: [string, unknown]): entry is [string, number] => typeof entry[1] === "number";

/** `learned` holds tendencies from 0 to 1 and, under "markets", experience per market from -1 to 1. */
function Learned({ learned }: { learned: Detail["learned"] }) {
  const tendencies = Object.entries(learned).filter(isNumber);
  const { markets } = learned;
  const experience = typeof markets === "object" && markets !== null ? Object.entries(markets).filter(isNumber) : [];
  return (
    <Pane title="Learned tendencies" note="These shift as results come in.">
      {tendencies.length === 0 && experience.length === 0 && <Empty>Nothing learned yet.</Empty>}
      <div className="grid gap-x-10 gap-y-5 md:grid-cols-2">
        {tendencies.length > 0 && (
          <div>
            <h3 className="mb-2 font-semibold">Leanings, 0 to 1</h3>
            <Meters items={tendencies.toSorted((a, b) => b[1] - a[1]).map(([key, value]) => ({ label: words(key), value }))} />
          </div>
        )}
        {experience.length > 0 && (
          <div>
            <h3 className="mb-0.5 font-semibold">Experience per market, −1 to 1</h3>
            <Facts items={experience.toSorted((a, b) => b[1] - a[1]).map(([key, value]) => [words(key), <Score key={key} value={value} />])} />
          </div>
        )}
      </div>
    </Pane>
  );
}

function Decisions({ id, closed }: { id: number; closed: boolean }) {
  const feed = useFeed<Schema<"DecisionOut">>("hour", `/ceos/${id}/decisions`, { limit: 5 });
  return (
    <Pane title="Recent decisions">
      <Loaded query={feed}>
        {() =>
          feed.items.length ? (
            <div className="divide-y divide-line-strong">
              {feed.items.map((d) => <Decision key={d.id} decision={d} />)}
            </div>
          ) : (
            <Empty>{closed ? "No decisions were made." : "No decisions yet. Each CEO decides once per virtual day."}</Empty>
          )
        }
      </Loaded>
      <LoadOlder feed={feed} />
    </Pane>
  );
}

const SCOPES: { value: "short_term" | "long_term"; label: string }[] = [
  { value: "short_term", label: "Short term" },
  { value: "long_term", label: "Long term" },
];
const FIRST_MEMORIES = 15;
/** The most the API returns per kind of memory. */
const MOST_MEMORIES = 200;

function Memory({ id }: { id: number }) {
  const [scope, setScope] = useState<"short_term" | "long_term">("short_term");
  const [all, setAll] = useState(false);
  const memory = useApi<Schema<"CeoMemoryOut">>("day", `/ceos/${id}/memory`, { limit: MOST_MEMORIES });
  return (
    <Pane
      title="Memory"
      note={scope === "short_term" ? "Newest first. Importance runs from 0 to 1." : "Most important first. Importance runs from 0 to 1."}
      actions={<Choice label="Memory" value={scope} options={SCOPES} onChange={(next) => { setScope(next); setAll(false); }} />}
    >
      <Loaded query={memory}>
        {(data) => {
          const items = data[scope];
          if (items.length === 0) return <Empty>Nothing remembered yet. Memories are written when a day closes.</Empty>;
          return (
            <>
              <ul className="divide-y divide-line">
                {(all ? items : items.slice(0, FIRST_MEMORIES)).map((m) => (
                  <li key={m.id} className="py-2">
                    <p className="narrow flex justify-between gap-4 text-sm text-muted tabular-nums">
                      <span>{words(m.kind)}, day {m.day}</span>
                      <span>Importance {decimal(m.importance, 2)}</span>
                    </p>
                    <p className="wrap-break-word">{m.content}</p>
                  </li>
                ))}
              </ul>
              {!all && items.length > FIRST_MEMORIES && (
                <Button className="mt-4" onClick={() => setAll(true)}>{items.length < MOST_MEMORIES ? `Show all ${items.length}` : `Show the first ${MOST_MEMORIES}`}</Button>
              )}
            </>
          );
        }}
      </Loaded>
    </Pane>
  );
}

function Profile({ id }: { id: number }) {
  const query = useApi<Detail>("hour", `/ceos/${id}`);
  const ceo = query.data;
  if (query.error instanceof ApiError && query.error.status === 404) return <UnknownCeo />;
  if (!ceo) return <Page title="CEO"><Panes><Pane><Loaded query={query}>{() => null}</Loaded></Pane></Panes></Page>;

  const closed = ceo.company.closed_day !== null;
  return (
    <Page
      title={ceo.name}
      note={<>{ceo.archetype}, {closed ? "formerly of" : "runs"} <CompanyLink company={ceo.company} /></>}
      actions={
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
          <WorldLink show="ceo" id={ceo.id} />
          <Status value={ceo.agent_status} label={ceo.agent_status === "thinking" ? "Thinking now" : undefined} />
        </div>
      }
    >
      {ceo.mind && <InnerLife mind={ceo.mind} />}
      <Character ceo={ceo} />
      <Performance ceo={ceo} />
      <Panes columns="xl:grid-cols-2">
        <Strategy companyId={ceo.company.id} closed={closed} />
        <Learned learned={ceo.learned} />
      </Panes>
      <Panes columns="xl:grid-cols-[1fr_26rem]">
        <Decisions id={id} closed={closed} />
        <Memory id={id} />
      </Panes>
    </Page>
  );
}

export function Ceo() {
  const { id = "" } = useParams();
  // Remounting per CEO keeps the previous person's figures from showing under a new name.
  return /^\d{1,9}$/.test(id) ? <Profile key={id} id={Number(id)} /> : <UnknownCeo />;
}
