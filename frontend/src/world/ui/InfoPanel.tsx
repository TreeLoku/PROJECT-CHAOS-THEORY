import type { ReactNode } from "react";
import { count, hour, price } from "../../lib/format.ts";
import { CompanyLink } from "../../ui/bits.tsx";
import { Button, Facts } from "../../ui/layout.tsx";
import type { Selection } from "../contract.ts";
import type { Resident } from "../data.ts";
import { useNow } from "../people/now.ts";
import { actions, useView } from "../store.ts";
import { CeoPanel } from "./CeoPanel.tsx";
import { employerText, jobText, placeFacts, placeName, residentActivity, segmentText } from "./facts.ts";
import type { HudProps } from "./Hud.tsx";
import { PANEL, PlaceButton, Swatch } from "./parts.tsx";
import { placeKind, PlacePanel } from "./PlacePanel.tsx";
import { HOUR, moment, useWorldTime } from "./time.ts";

function ResidentPanel({ person, state, clock, status }: HudProps & { person: Resident }) {
  const time = useWorldTime(clock, status, HOUR);
  const seen = useNow(`resident:${person.id}`, state.city, clock);
  const company = state.city.companies.find((c) => c.id === person.company_id);
  const works = person.employer !== null;
  return (
    <div className="px-3 py-2.5">
      <p className="mb-1 text-lg">{seen?.text ?? residentActivity(state, person, time)}</p>
      <Facts
        items={[
          ["Employer", company ? <CompanyLink key="e" company={company} /> : employerText(state.city, person)],
          ...(works ? [
            ["Job", jobText(person)],
            ["Pay per day", price(person.salary)],
            ["Shift", person.shift_start === null || person.shift_end === null ? "None" : `${hour(person.shift_start)} to ${hour(person.shift_end)}`],
          ] satisfies [string, string][] : []),
          ["As a customer", segmentText(person.segment)],
        ]}
      />
    </div>
  );
}

function DeliveryPanel({ id, state: { city: state }, city }: HudProps & { id: number }) {
  const delivery = state.deliveries.find((d) => d.id === id);
  if (!delivery) return <p className="px-3 py-2.5 text-muted">This delivery is no longer listed. Only deliveries of today are shown.</p>;
  const company = state.companies.find((c) => c.id === delivery.company_id);
  return (
    <div className="px-3 py-2.5">
      <Facts
        items={[
          ["Supplier", <PlaceButton key="s" state={state} city={city} place={`supplier:${delivery.supplier_id}`} />],
          ["Material", delivery.resource],
          ["Quantity", `${count(delivery.quantity)} units`],
          ["Amount", price(delivery.amount)],
          ["For", company ? <CompanyLink key="c" company={company} /> : "Unknown company"],
          ["Destination", <PlaceButton key="d" state={state} city={city} place={delivery.place} />],
          ["Booked", moment(delivery.tick)],
        ]}
      />
      <p className="mt-2 text-sm text-muted">These figures are made up. The real supplier is not involved.</p>
    </div>
  );
}

/** Title, a line below it, and the body for whatever is selected. */
function describe(selection: Selection, hud: HudProps): { title: ReactNode; note: string | null; body: ReactNode } {
  const { city: state, residents } = hud.state;
  switch (selection.type) {
    case "ceo": {
      const ceo = state.ceos.find((c) => c.id === selection.id);
      const company = state.companies.find((c) => c.id === ceo?.company_id);
      return {
        title: ceo ? <span className="flex items-baseline gap-2"><Swatch ceo={ceo.name} />{ceo.name}</span> : "Unknown CEO",
        note: company ? `CEO of ${company.name}` : null,
        body: <CeoPanel {...hud} id={selection.id} />,
      };
    }
    case "resident": {
      const person = residents.find((r) => r.id === selection.id);
      return {
        title: person?.name ?? "Unknown resident", note: person ? "Resident" : null,
        body: person ? <ResidentPanel {...hud} person={person} /> : <p className="px-3 py-2.5 text-muted">Nobody with this number lives here.</p>,
      };
    }
    case "delivery": return { title: "Delivery", note: null, body: <DeliveryPanel {...hud} id={selection.id} /> };
    case "place": {
      const facts = placeFacts(hud.state, hud.city, selection.id);
      return { title: placeName(state, selection.id), note: placeKind(state, facts), body: <PlacePanel {...hud} facts={facts} /> };
    }
  }
}

export function InfoPanel(hud: HudProps) {
  const selected = useView((v) => v.selected);
  const follow = useView((v) => v.follow);
  // Whoever the camera follows stays on the panel, also after something else was looked at and closed.
  const followed = follow?.id;
  const selection: Selection | null = selected ?? (followed === undefined ? null : { type: "ceo", id: followed });
  if (!selection) return null;

  const { title, note, body } = describe(selection, hud);
  const isFollowed = selection.type === "ceo" && selection.id === followed;
  const close = () => {
    if (isFollowed) actions.stopFollowing();
    actions.select(null);
  };
  return (
    <aside aria-label="Details" className={`${PANEL} flex min-h-0 flex-col md:max-h-[calc(100%-11rem)]`}>
      <header className="flex shrink-0 items-start justify-between gap-3 border-b border-line py-2 pr-2 pl-3">
        <div className="min-w-0">
          <h2 className="wide text-lg leading-snug font-semibold wrap-break-word">{title}</h2>
          {note && <p className="text-sm text-muted">{note}</p>}
        </div>
        <Button aria-label={isFollowed ? "Stop following and close" : "Close details"} onClick={close}>Close</Button>
      </header>
      {/* The key makes every new selection start at the top. */}
      <div key={`${selection.type}:${selection.id}`} className="min-h-0 overflow-y-auto">{body}</div>
    </aside>
  );
}
