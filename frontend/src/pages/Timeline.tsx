import { useState } from "react";
import type { Schema } from "../api/client.ts";
import { useFeed, useStatus } from "../api/hooks.ts";
import { hour } from "../lib/format.ts";
import { Choice, CompanyLink } from "../ui/bits.tsx";
import { Empty, Loaded, LoadOlder, Page, Pane, Panes } from "../ui/layout.tsx";

type Event = Schema<"EventOut">;

const SCOPES = [
  { value: "major", label: "Major milestones" },
  { value: "all", label: "Everything" },
];

const CATEGORIES = [
  { value: "", label: "All" },
  { value: "world", label: "World" },
  { value: "company", label: "Companies" },
  { value: "market", label: "Markets" },
  { value: "deal", label: "Deals" },
  { value: "finance", label: "Finance" },
  { value: "labour", label: "Labour" },
];

/**
 * What outlasts `end_day` for each kind of world event (backend/chaos/engine/economy.py).
 * Rates and tastes move for good: their `end_day` only spaces out similar events.
 */
const LASTING: Record<string, string> = {
  tax_change: "Applies until the rate changes again",
  interest_rate: "Applies until the rate changes again",
  preference_shift: "Permanent change",
  opportunity: "Permanent change",
};

const isTemporary = (e: Event): e is Event & { end_day: number } => e.end_day !== null && !(e.kind in LASTING);

function Effect({ event, today }: { event: Event; today: number }) {
  if (event.category !== "world" || event.end_day === null) return null;
  if (!isTemporary(event)) return <p className="mt-0.5 text-sm text-muted">{LASTING[event.kind]}</p>;
  const active = event.end_day >= today;
  return (
    <p className={`mt-0.5 flex items-center gap-1.5 text-sm ${active ? "" : "text-muted"}`}>
      <span aria-hidden className={`size-2 ${active ? "bg-amber" : "bg-line-strong"}`} />
      {active ? `In effect until the end of day ${event.end_day}` : `Ended on day ${event.end_day}`}
      {event.kind === "technology" && ", the labour saving is permanent"}
    </p>
  );
}

function Entry({ event, today }: { event: Event; today: number }) {
  const place = [event.region?.name, event.market?.name].filter(Boolean).join(", ");
  return (
    <li className="grid grid-cols-[3rem_1fr] gap-x-3 py-2.5 first:pt-0">
      <span className="narrow pt-px text-sm text-muted tabular-nums">{hour(event.hour)}</span>
      <div className="min-w-0">
        <p className={event.major ? "text-lg leading-snug font-semibold" : undefined}>{event.title}</p>
        {event.description && <p className="max-w-prose text-muted">{event.description}</p>}
        <Effect event={event} today={today} />
        {(event.company || event.other_company || place) && (
          <p className="mt-0.5 flex flex-wrap gap-x-4 text-sm">
            {event.company && <CompanyLink company={event.company} />}
            {event.other_company && <CompanyLink company={event.other_company} />}
            {place && <span className="text-muted">{place}</span>}
          </p>
        )}
      </div>
    </li>
  );
}

function Days({ events, today }: { events: Event[]; today: number }) {
  const days = new Map<number, Event[]>();
  for (const e of events) days.set(e.day, [...(days.get(e.day) ?? []), e]);
  return [...days].map(([day, items]) => (
    <section key={day} className="grid gap-x-6 gap-y-2 border-b border-line py-4 last:border-0 md:grid-cols-[6.5rem_1fr]">
      <h2 className="wide text-lg font-semibold">Day {day}</h2>
      <ol className="divide-y divide-line">
        {items.map((e) => <Entry key={e.id} event={e} today={today} />)}
      </ol>
    </section>
  ));
}

/** World events last at most 30 days and start at most once a day, so one page holds all that still run. */
function InEffect({ today }: { today: number }) {
  const world = useFeed<Event>("hour", "/events", { category: "world", limit: 40 });
  const running = world.items.filter((e) => isTemporary(e) && e.end_day >= today);
  return (
    <Pane title="In effect now" className="xl:sticky xl:top-0">
      <Loaded query={world}>
        {() =>
          running.length ? (
            <ul className="divide-y divide-line">
              {running.map((e) => (
                <li key={e.id} className="py-2 first:pt-0">
                  <p>{e.title}</p>
                  <p className="text-muted">{e.description}</p>
                  <p className="narrow text-sm text-muted">Day {e.day} to day {e.end_day}</p>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No temporary world event is running.</Empty>
          )
        }
      </Loaded>
    </Pane>
  );
}

export function Timeline() {
  const [scope, setScope] = useState("major");
  const [category, setCategory] = useState("");
  const status = useStatus();
  const today = status.data?.day ?? 0;
  const feed = useFeed<Event>("hour", "/events", { major: scope === "major" ? true : undefined, category, limit: 50 });
  const kind = CATEGORIES.find((c) => c.value === category)?.label.toLowerCase();

  return (
    <Page title="Timeline" note="The history of Novara, newest first." actions={<Choice label="Detail" value={scope} options={SCOPES} onChange={setScope} />}>
      <Panes columns="xl:grid-cols-[1fr_24rem]">
        <Pane className="max-xl:order-last">
          <Choice label="Category" value={category} options={CATEGORIES} onChange={setCategory} />
          <div className="mt-2">
            <Loaded query={feed}>
              {() =>
                feed.items.length ? (
                  <Days events={feed.items} today={today} />
                ) : (
                  <Empty>
                    {`Nothing${scope === "major" ? " major" : ""} recorded${category ? ` under ${kind}` : ""} so far.`}
                    {scope === "major" && category && " Choose Everything to include smaller events."}
                  </Empty>
                )
              }
            </Loaded>
          </div>
          <LoadOlder feed={feed} />
        </Pane>
        {status.data && <div className="bg-ground"><InEffect today={today} /></div>}
      </Panes>
    </Page>
  );
}
