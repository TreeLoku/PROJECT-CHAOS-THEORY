import type { Schema } from "../../api/client.ts";
import { useSession } from "../../api/hooks.ts";
import { useLiveState } from "../../api/live.tsx";
import { count } from "../../lib/format.ts";
import { Status, TextLink } from "../../ui/bits.tsx";
import { Controls, phase } from "../../ui/shell.tsx";
import { useView } from "../store.ts";
import { dayOf, hourOf, type WorldClock } from "../clock.ts";
import type { CityState } from "../data.ts";
import { PANEL } from "./parts.tsx";
import { clockTime, MINUTE, useWorldTime } from "./time.ts";

function Time({ clock, status }: { clock: WorldClock; status: Schema<"WorldStatus"> }) {
  const time = useWorldTime(clock, status, MINUTE);
  const started = status.current_tick >= 0;
  return (
    <p className="flex items-baseline gap-x-3 whitespace-nowrap">
      <span className="wide text-lg font-semibold tabular-nums">Day {dayOf(time)}, {started ? clockTime(time) : "00:00"}</span>
      <span className="text-sm text-muted">{started ? phase(Math.floor(hourOf(time))) : "Not started"}</span>
    </p>
  );
}

const LIVE = { live: "Live", offline: "Reconnecting", connecting: "Connecting" };

export function TopStrip({ state, clock, status }: { state: CityState; clock: WorldClock; status: Schema<"WorldStatus"> }) {
  const live = useLiveState();
  const session = useSession().data;
  // On a phone the details need the room.
  const reading = useView((v) => v.selected !== null || v.follow !== null);
  const bought = state.purchases.filter((p) => p.tick === state.tick).length;
  const counters: [label: string, value: number][] = [
    ["residents", state.population], ["working", state.employed], ["unemployed", state.unemployed], ["active companies", state.active_companies],
    ["purchases this hour", bought], ["deliveries today", state.deliveries.length],
  ];
  return (
    <div className="flex flex-wrap items-start gap-2">
      <section aria-label="Time" className={`${PANEL} flex min-h-11 flex-wrap items-center gap-x-5 gap-y-1 px-3 py-1.5`}>
        <Time clock={clock} status={status} />
        <div className="flex gap-3 text-sm">
          <Status value={status.status} />
          <Status value={live} label={LIVE[live]} />
        </div>
        {session?.admin ? <Controls status={status} /> : <span className="text-sm"><TextLink to="/settings">Sign in to control</TextLink></span>}
      </section>
      <dl aria-label="The city in figures" className={`${PANEL} flex min-h-11 max-w-full items-center gap-x-4 overflow-x-auto px-3 py-1.5 ${reading ? "max-md:hidden" : ""}`}>
        {counters.map(([label, value]) => (
          <div key={label} className="flex flex-row-reverse items-baseline gap-1.5 whitespace-nowrap">
            <dt className="narrow text-sm text-muted">{label}</dt>
            <dd className="font-semibold tabular-nums">{count(value)}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
