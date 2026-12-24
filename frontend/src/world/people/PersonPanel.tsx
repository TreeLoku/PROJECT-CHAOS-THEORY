import { useEffect, useState } from "react";
import { euros, words } from "../../lib/format.ts";
import { CompanyLink, Signed, Status, TextLink } from "../../ui/bits.tsx";
import type { WorldClock } from "../clock.ts";
import type { CityState, PeopleState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { actions, useView } from "../store.ts";
import type { Ceo, Step } from "./journeys.ts";
import { ceoColor } from "./looks.ts";
import { activity, clockTime, placeName } from "./names.ts";
import { stage } from "./stage.ts";

interface Props {
  state: PeopleState;
  map: City;
  clock: WorldClock;
}

/** Reads the frame loop's state a few times a second; that is as fast as anyone can read. */
function useMoment(key: string, clock: WorldClock): { step: Step | null; now: number; riding: boolean } {
  const read = () => {
    const person = stage.people.get(key);
    return { step: person?.step ?? null, now: clock.read(), riding: person?.state === "ride" };
  };
  const [moment, setMoment] = useState(read);
  useEffect(() => {
    const refresh = () => setMoment(read());
    refresh();
    const timer = setInterval(refresh, 400);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `read` depends on these two only
  }, [key, clock]);
  return moment;
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="border-t border-line py-2">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}

function Close() {
  return (
    <button type="button" aria-label="Close panel" onClick={() => { actions.stopFollowing(); actions.select(null); }} className="-m-1 size-8 shrink-0 text-lg text-muted hover:text-ink">
      ×
    </button>
  );
}

const SOURCE: Record<string, string> = { mock: "Rule-based decision", fallback: "Rule-based decision", ai: "AI decision", cached: "AI decision" };

function Follow({ id }: { id: number }) {
  const follow = useView((view) => (view.mode === "follow" && view.follow?.id === id ? view.follow.mode : null));
  if (!follow) {
    return (
      <button type="button" onClick={() => actions.follow(id)} className="w-full bg-amber py-2.5 text-base font-semibold tracking-wide text-ground hover:brightness-110">
        FOLLOW
      </button>
    );
  }
  const choice = "flex-1 border border-line-strong py-2 text-sm text-muted hover:text-ink aria-pressed:border-amber aria-pressed:text-ink";
  return (
    <div className="flex gap-2">
      <button type="button" aria-pressed={follow === "close"} onClick={() => actions.follow(id, "close")} className={choice}>Close</button>
      <button type="button" aria-pressed={follow === "cinematic"} onClick={() => actions.follow(id, "cinematic")} className={choice}>Cinematic</button>
      <button type="button" onClick={actions.stopFollowing} className="flex-1 bg-ink py-2 text-sm font-semibold text-ground hover:bg-amber">Stop</button>
    </div>
  );
}

function Destination({ step, city, now, riding }: { step: Step | null; city: CityState; now: number; riding: boolean }) {
  if (step?.doing !== "travel") return <span className="text-muted">None, already there</span>;
  const name = placeName(step.place, city);
  return <>{name.charAt(0).toUpperCase() + name.slice(1)}, {now < step.end ? "arrives" : "arrived"} at {clockTime(step.end)} {riding ? "by car" : ""}</>;
}

function Agenda({ ceo, city, now }: { ceo: Ceo; city: CityState; now: number }) {
  const today = ceo.visits.filter((v) => v.end_tick > now - 12 && v.status !== "cancelled").slice(0, 4);
  if (today.length === 0) return null;
  return (
    <Row label="Appointments">
      <ul className="space-y-1.5">
        {today.map((v) => (
          <li key={v.id} className="grid grid-cols-[3rem_1fr] gap-2">
            <span className="text-muted tabular-nums">{clockTime(v.start_tick)}</span>
            <span>
              {v.purpose}
              {v.other_ceo_id !== null && <span className="text-muted"> With {city.ceos.find((c) => c.id === v.other_ceo_id)?.name}.</span>}
              {v.outcome && <span className="block text-muted">{v.outcome}</span>}
            </span>
          </li>
        ))}
      </ul>
    </Row>
  );
}

function CeoPanel({ ceo, state, clock }: { ceo: Ceo } & Omit<Props, "map">) {
  const { city } = state;
  const { step, now, riding } = useMoment(`ceo:${ceo.id}`, clock);
  const company = city.companies.find((c) => c.id === ceo.company_id);
  const decision = ceo.latest_decision;
  return (
    <>
      <header className="flex items-start gap-3 pb-3">
        <span aria-hidden className="mt-1 h-9 w-1.5 shrink-0" style={{ background: ceoColor(ceo.name) }} />
        <div className="min-w-0 flex-1">
          <h2 className="wide text-xl leading-tight font-semibold"><TextLink to={`/ceos/${ceo.id}`}>{ceo.name}</TextLink></h2>
          {company && <p className="mt-0.5"><CompanyLink company={company} /></p>}
        </div>
        <Close />
      </header>
      <Follow id={ceo.id} />
      <dl className="mt-3">
        <Row label="Now">{step ? activity(step, city, now) : "Not in the city yet"}
          {step?.visit && <span className="block text-muted">{step.visit.purpose}</span>}
        </Row>
        <Row label="Destination"><Destination step={step} city={city} now={now} riding={riding} /></Row>
        {ceo.mood_event && ceo.mood && <Row label={ceo.mood === "good" ? "In high spirits" : "Has had bad news"}>{ceo.mood_event.title}</Row>}
        {company && (
          <Row label="Company">
            <span className="mb-1.5 block"><Status value={company.established ? company.status : "pending"} label={company.established ? undefined : "Not founded yet"} /></span>
            <span className="grid grid-cols-3 gap-2">
              <span><span className="block text-xs text-muted">Value</span>{euros(company.valuation)}</span>
              <span><span className="block text-xs text-muted">Revenue, 7 days</span>{euros(company.revenue_7d)}</span>
              <span><span className="block text-xs text-muted">Profit, 7 days</span><Signed value={company.profit_7d}>{euros(company.profit_7d)}</Signed></span>
            </span>
          </Row>
        )}
        <Row label={decision ? `${SOURCE[decision.source] ?? "Latest decision"}, day ${decision.day}` : "Latest decision"}>
          {decision ? <><span className="font-semibold">{words(decision.type)}.</span> {decision.summary}</> : <span className="text-muted">None yet. Each CEO decides once per virtual day.</span>}
        </Row>
        <Row label="Objective">{ceo.objective ?? <span className="text-muted">Not set yet</span>}</Row>
        <Agenda ceo={ceo} city={city} now={now} />
      </dl>
    </>
  );
}

function ResidentPanel({ id, state, clock }: { id: number } & Omit<Props, "map">) {
  const { city, residents } = state;
  const { step, now } = useMoment(`resident:${id}`, clock);
  const person = residents.find((r) => r.id === id);
  if (!person) return null;
  const company = person.company_id === null ? undefined : city.companies.find((c) => c.id === person.company_id);
  const employer = company ? <CompanyLink company={company} /> : person.employer === "government" ? "Government of Novara" : person.employer === "general" ? "An established company" : "None, looking for work";
  const purchase = step?.purchase;
  return (
    <>
      <header className="flex items-start gap-3 pb-3">
        <div className="min-w-0 flex-1">
          <h2 className="wide text-lg leading-tight font-semibold">{person.name}</h2>
          <p className="mt-0.5 text-muted">Resident of {city.regions.find((r) => r.id === person.region_id)?.city}</p>
        </div>
        <Close />
      </header>
      <dl>
        <Row label="Now">{step ? activity(step, city, now) : "At home"}</Row>
        <Row label="Employer">{employer}</Row>
        {person.employer && <Row label="Job">{words(person.role ?? "staff")}{person.salary !== null && <>, {euros(person.salary)} a day</>}</Row>}
        {person.shift_start !== null && person.shift_end !== null && <Row label="Working hours">{clockTime(person.shift_start)} to {clockTime(person.shift_end)}</Row>}
        {purchase && (
          <Row label={`Purchase at ${clockTime(purchase.tick)}`}>
            {euros(purchase.amount)}{purchase.items.length > 0 && <>: {purchase.items.map((item) => `${item.quantity} × ${item.product}`).join(", ")}</>}
          </Row>
        )}
        <Row label="Customer group">{words(person.segment)}</Row>
      </dl>
    </>
  );
}

/** Everything about the selected person. Stays open while following. Renders nothing when no person is selected. */
export function PersonPanel(props: Props) {
  const selected = useView((view) => view.selected);
  if (selected?.type !== "ceo" && selected?.type !== "resident") return null;
  const ceo = selected.type === "ceo" ? props.state.city.ceos.find((c) => c.id === selected.id) : undefined;
  if (selected.type === "ceo" && !ceo) return null;
  return (
    <section aria-label="Selected person" className="max-h-full w-80 overflow-y-auto border border-line-strong bg-ground/92 p-4 backdrop-blur-sm">
      {ceo ? <CeoPanel key={ceo.id} ceo={ceo} state={props.state} clock={props.clock} /> : <ResidentPanel key={selected.id} id={selected.id as number} state={props.state} clock={props.clock} />}
    </section>
  );
}
