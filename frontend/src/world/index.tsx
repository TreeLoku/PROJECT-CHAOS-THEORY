import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { useStatus } from "../api/hooks.ts";
import { Button } from "../ui/layout.tsx";
import { WorldClock } from "./clock.ts";
import { useCity, useWorldState } from "./data.ts";
import { Scene } from "./Scene.tsx";
import { actions } from "./store.ts";
import { Hud } from "./ui/Hud.tsx";

/** The 3D city. This module is loaded only when somebody opens /world, so its libraries stay out of the dashboard. */
export default function World() {
  const status = useStatus().data;
  const { data, error, retry } = useWorldState();
  const city = useCity(data);
  const [clock] = useState(() => {
    const made = new WorldClock();
    const hour = import.meta.env.DEV ? new URLSearchParams(location.search).get("hour") : null;
    if (hour) made.pinned = Number(hour);
    return made;
  });
  const [params] = useSearchParams();
  const [ceo, company] = [params.get("ceo"), params.get("company")];

  useEffect(() => {
    document.title = "3D world | Novara";
    return actions.reset;
  }, []);
  useEffect(() => {
    if (status) clock.sync(status);
  }, [clock, status]);

  // /world?ceo=3 and /world?company=3 come from the pages about them.
  const ready = Boolean(city && data);
  useEffect(() => {
    if (!city || !data) return;
    if (ceo && data.city.ceos.some((c) => c.id === Number(ceo))) actions.follow(Number(ceo));
    const home = data.city.companies.find((c) => c.id === Number(company))?.home_property_id;
    const place = home ? city.place(`property:${home}`) : null;
    if (place) {
      actions.select({ type: "place", id: place.id });
      actions.flyTo(place.centre, 70);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a link is followed once, not again with every new hour
  }, [ready, ceo, company]);

  return (
    <main className="absolute inset-0 overflow-hidden bg-ground">
      <h1 className="sr-only">3D world</h1>
      {data && city && status ? (
        <>
          <Scene state={data} city={city} clock={clock} />
          <Hud state={data} city={city} clock={clock} status={status} />
        </>
      ) : error ? (
        <div className="p-6">
          <p role="alert" className="max-w-prose">{error.message}</p>
          <Button className="mt-4" onClick={retry}>Try again</Button>
        </div>
      ) : (
        <p className="p-6 text-muted">Drawing the city</p>
      )}
    </main>
  );
}
