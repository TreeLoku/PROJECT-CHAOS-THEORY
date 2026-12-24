import { useState } from "react";
import type { Schema } from "../../api/client.ts";
import { useFeed } from "../../api/hooks.ts";
import { count } from "../../lib/format.ts";
import { Button, Empty, Loaded } from "../../ui/layout.tsx";
import type { WorldClock } from "../clock.ts";
import type { CityState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { actions, useView } from "../store.ts";
import { ceoActivity, companyOf, regionName } from "./facts.ts";
import { goToCeo, goToDistrict } from "./go.ts";
import { PANEL, Swatch } from "./parts.tsx";
import { Search } from "./Search.tsx";
import { HOUR, moment, readTime, useWorldTime } from "./time.ts";

interface Props {
  state: CityState;
  city: City;
  clock: WorldClock;
  status: Schema<"WorldStatus">;
}

function Ceos({ state, city, clock, status, onChoose }: Props & { onChoose: () => void }) {
  const time = useWorldTime(clock, status, HOUR);
  const selected = useView((v) => (v.selected?.type === "ceo" ? v.selected.id : null));
  const following = useView((v) => v.follow?.id ?? null);
  return (
    <ul className="divide-y divide-line">
      {state.ceos.map((ceo) => (
        <li
          key={ceo.id}
          className={`flex items-center gap-2 border-l-2 pr-2 hover:bg-raised ${ceo.id === selected ? "border-l-amber" : "border-l-transparent"}`}
        >
          <button
            type="button"
            aria-pressed={ceo.id === selected}
            onClick={() => { goToCeo(state, city, ceo, readTime(clock, status)); onChoose(); }}
            className="min-w-0 flex-1 py-1.5 pl-2.5 text-left"
          >
            <span className="flex items-baseline gap-2">
              <Swatch ceo={ceo.name} />
              <span className="font-semibold">{ceo.name}</span>
              <span className="narrow truncate text-sm text-muted">{companyOf(state, ceo)?.name}</span>
            </span>
            <span className="narrow block truncate pl-4.5 text-sm text-muted">{ceoActivity(state, ceo, time)}</span>
          </button>
          {ceo.id === following ? (
            <Button aria-label={`Stop following ${ceo.name}`} onClick={actions.stopFollowing}>Stop</Button>
          ) : (
            <Button aria-label={`Follow ${ceo.name}`} onClick={() => { actions.follow(ceo.id); onChoose(); }}>Follow</Button>
          )}
        </li>
      ))}
    </ul>
  );
}

function Districts({ state, city, onChoose }: Pick<Props, "state" | "city"> & { onChoose: () => void }) {
  return (
    <ul className="divide-y divide-line">
      {state.regions.map((region) => (
        <li key={region.id}>
          <button type="button" onClick={() => { goToDistrict(city, region.id); onChoose(); }} className="w-full px-3 py-1.5 text-left hover:bg-raised">
            <span className="block font-semibold">{region.name}</span>
            <span className="narrow block text-sm text-muted">
              {count(region.population)} residents, {count(region.properties_leased)} of {count(region.properties)} buildings leased
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Events({ state }: { state: CityState }) {
  const major = useFeed<Schema<"EventOut">>("hour", "/events", { major: true, limit: 5 });
  return (
    <div className="px-3 py-2">
      <h3 className="font-semibold">In force now</h3>
      {state.effects.length ? (
        <ul className="divide-y divide-line">
          {state.effects.map((effect) => (
            <li key={effect.id} className="py-1.5">
              <p>{effect.title}</p>
              <p className="narrow text-sm text-muted">
                {effect.end_day <= state.day ? "Last day today" : `Until day ${effect.end_day}`}{effect.region_id === null ? "" : `, ${regionName(state, effect.region_id)} only`}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No world event is in force.</Empty>
      )}
      <h3 className="mt-3 font-semibold">Recent major events</h3>
      <Loaded query={major}>
        {() => major.items.length ? (
          <ol className="divide-y divide-line">
            {major.items.map((event) => (
              <li key={event.id} className="py-1.5">
                <p>{event.title}</p>
                <p className="narrow text-sm text-muted tabular-nums">{moment(event.tick)}</p>
              </li>
            ))}
          </ol>
        ) : (
          <Empty>No major events yet.</Empty>
        )}
      </Loaded>
    </div>
  );
}

const TABS = [["ceos", "CEOs"], ["districts", "Districts"], ["events", "Events"]] as const;
type Tab = (typeof TABS)[number][0];

/** On a phone an open list hides the city, so it closes once something is chosen. */
const isNarrow = () => window.innerWidth < 768;

/** Everything on the left: search, and one list at a time below it. */
export function Browse(props: Props) {
  const { state, city, clock, status } = props;
  const [tab, setTab] = useState<Tab | null>(() => (isNarrow() ? null : "ceos"));
  const reading = useView((v) => v.selected !== null || v.follow !== null);
  const done = () => {
    if (isNarrow()) setTab(null);
  };
  return (
    <div className="flex min-h-0 w-full flex-col gap-2 md:w-64">
      <Search state={state} city={city} now={() => readTime(clock, status)} onChoose={done} />
      <section aria-label="Browse the city" className={`${PANEL} flex min-h-0 flex-col max-md:max-h-[45dvh] ${reading ? "max-md:hidden" : ""}`}>
        <div className="flex shrink-0 gap-4 px-3">
          {TABS.map(([key, label]) => (
            <button
              key={key}
              type="button"
              aria-expanded={tab === key}
              onClick={() => setTab(tab === key ? null : key)}
              className="border-b-2 border-transparent py-1.5 text-sm text-muted hover:text-ink aria-expanded:border-amber aria-expanded:text-ink"
            >
              {label}
            </button>
          ))}
        </div>
        {tab && (
          <div className="min-h-0 overflow-y-auto border-t border-line md:max-h-66">
            {tab === "ceos" && <Ceos {...props} onChoose={done} />}
            {tab === "districts" && <Districts state={state} city={city} onChoose={done} />}
            {tab === "events" && <Events state={state} />}
          </div>
        )}
      </section>
    </div>
  );
}
