import type { Schema } from "../api/client.ts";
import { hour } from "../lib/format.ts";
import { CompanyLink } from "./bits.tsx";

/** Events, newest first, each stamped with the virtual time it happened. */
export function EventList({ events, detailed = false }: { events: Schema<"EventOut">[]; detailed?: boolean }) {
  return (
    <ol className="divide-y divide-line">
      {events.map((event) => (
        <li key={event.id} className="grid grid-cols-[6.5rem_1fr] gap-3 py-2">
          <span className="narrow text-sm text-muted tabular-nums">
            Day {event.day}, {hour(event.hour)}
          </span>
          <div className="min-w-0">
            <p className={event.major ? "font-semibold" : undefined}>{event.title}</p>
            {detailed && event.description && <p className="max-w-prose text-muted">{event.description}</p>}
            {detailed && (event.company || event.other_company) && (
              <p className="mt-0.5 flex flex-wrap gap-x-3 text-sm">
                {event.company && <CompanyLink company={event.company} />}
                {event.other_company && <CompanyLink company={event.other_company} />}
              </p>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
