import type { Schema } from "../../api/client.ts";
import { euros, hour, words } from "../../lib/format.ts";
import { CeoLink, Choice, CompanyLink, Signed, Status } from "../../ui/bits.tsx";
import { Button, Facts } from "../../ui/layout.tsx";
import { closest, outing, Thoughts } from "../../ui/mind.tsx";
import { hourOf } from "../clock.ts";
import type { FollowMode } from "../contract.ts";
import { useNow } from "../people/now.ts";
import { actions, useView } from "../store.ts";
import { ceoActivity, companyOf, currentVisit, nextVisit, visitsToday, type Ceo, type Visit } from "./facts.ts";
import type { HudProps } from "./Hud.tsx";
import { PlaceButton, Section } from "./parts.tsx";
import { HOUR, moment, useWorldTime } from "./time.ts";

const SOURCE: Record<Schema<"CityDecision">["source"], string> = {
  ai: "decided by a real AI model",
  mock: "decided by built-in rules",
  cached: "keeps to its last AI decision",
  fallback: "decided by built-in rules, because the AI gave no usable answer",
};

const DISTANCES: { value: FollowMode; label: string }[] = [{ value: "close", label: "Close up" }, { value: "cinematic", label: "Cinematic" }];

function FollowControls({ ceo }: { ceo: Ceo }) {
  const follow = useView((v) => v.follow);
  return (
    <div className="sticky top-0 z-1 flex min-h-13 flex-wrap items-center gap-x-4 gap-y-1 border-b border-line bg-ground px-3 py-2">
      {follow?.id === ceo.id ? (
        <>
          <Choice label="Following camera" value={follow.mode} options={DISTANCES} onChange={(mode) => actions.follow(ceo.id, mode)} />
          <Button className="ml-auto" onClick={actions.stopFollowing}>Stop following</Button>
        </>
      ) : (
        <Button tone="primary" className="w-full" onClick={() => actions.follow(ceo.id)}>Follow {ceo.name}</Button>
      )}
    </div>
  );
}

function Appointment({ visit, current }: { visit: Visit; current: boolean }) {
  return (
    <li aria-current={current ? "time" : undefined} className={`border-l-2 pb-3 pl-3 last:pb-0 ${current ? "border-amber" : "border-line-strong"}`}>
      <p className="flex justify-between gap-3 text-sm">
        <span className="font-semibold tabular-nums">{hour(Math.floor(hourOf(visit.start_tick)))}</span>
        <Status value={visit.status} />
      </p>
      <p>{visit.purpose}</p>
      {visit.outcome && <p className="text-muted">{visit.outcome}</p>}
    </li>
  );
}

/** Everything about one CEO below their name. */
export function CeoPanel({ id, state: { city: state }, city, clock, status }: HudProps & { id: number }) {
  const time = useWorldTime(clock, status, HOUR);
  const seen = useNow(`ceo:${id}`, state, clock);
  const ceo = state.ceos.find((c) => c.id === id);
  if (!ceo) return <p className="px-3 py-2.5 text-muted">This CEO is not part of the current world.</p>;

  const company = companyOf(state, ceo);
  const today = visitsToday(ceo, time);
  const now = currentVisit(ceo, time);
  const next = nextVisit(ceo, time);
  const going = seen?.going;
  const destination = going?.place ?? (now ?? next)?.place;
  // On the street people are seen doing what is planned; a closed company or a CEO busy deciding says more than that.
  const outOfTheOrdinary = company?.closed_day != null || ceo.status === "thinking";
  const decision = ceo.latest_decision;
  return (
    <>
      <FollowControls ceo={ceo} />
      <div className="px-3 py-2.5">
        <p className="text-lg">{outOfTheOrdinary || !seen ? ceoActivity(state, ceo, time) : seen.text}</p>
        {now && seen && !outOfTheOrdinary && <p className="text-muted">{now.purpose}</p>}
        {!now && next && <p className="text-muted">Next: {next.purpose}</p>}
        {destination && (
          <p className="mt-1 text-sm"><span className="text-muted">{now && !going ? "Place: " : "Destination: "}</span><PlaceButton state={state} city={city} place={destination} />{going && <>, {going.byCar ? "by car, " : ""}arrives at {going.arrives}</>}</p>
        )}
        {ceo.mood_event && (
          <p className="mt-2 text-sm">
            {ceo.mind ? "On their mind" : ceo.mood === "good" ? "In good spirits" : "Worried"} since {moment(ceo.mood_event.tick)}: {ceo.mood_event.title}
          </p>
        )}
      </div>
      {today.length > 0 && (
        <Section title="Appointments today">
          <ol>{today.map((v) => <Appointment key={v.id} visit={v} current={v === now} />)}</ol>
        </Section>
      )}
      {company && (
        <Section title={company.name}>
          <Facts
            items={[
              ["Status", <Status key="s" value={company.established ? company.status : "waiting"} label={company.established ? undefined : "Not founded"} />],
              ["Valuation", euros(company.valuation)],
              ["Revenue, 7 days", euros(company.revenue_7d)],
              ["Profit, 7 days", <Signed key="p" value={company.profit_7d}>{euros(company.profit_7d)}</Signed>],
            ]}
          />
        </Section>
      )}
      {ceo.mind && (
        <Section title={`Feels ${ceo.mind.mood}`}>
          <Thoughts mind={ceo.mind} />
          <div className="mt-2">
            <Facts
              items={[
                ...(ceo.mind.goal ? [["Personal goal", ceo.mind.goal.label] as [string, string]] : []),
                ...ceo.mind.today.map((plan): [string, string] => [`${ceo.mind!.day >= state.day ? "Tomorrow, " : ""}${hour(plan.start_hour)}`, outing(ceo.mind!, plan)]),
                ...closest(ceo.mind, 3).map((f): [string, string] => [f.ceo, words(f.label)]),
              ]}
            />
          </div>
        </Section>
      )}
      <Section title="Current objective">
        <p>{ceo.objective ?? "No objective set yet."}</p>
      </Section>
      <Section title="Latest decision">
        {decision ? (
          <>
            <p className="mb-1 text-sm text-muted">{words(decision.type)}. Day {decision.day}, {SOURCE[decision.source]}.</p>
            <p>{decision.summary}</p>
          </>
        ) : (
          <p className="text-muted">No decision yet. Each CEO decides once per virtual day.</p>
        )}
      </Section>
      <p className="flex flex-wrap gap-x-4 border-t border-line px-3 py-2.5 text-sm">
        <span>Full page: <CeoLink ceo={ceo} /></span>
        {company && <span>Company: <CompanyLink company={company} /></span>}
      </p>
    </>
  );
}
