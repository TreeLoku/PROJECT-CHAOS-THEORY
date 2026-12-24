import { useState } from "react";
import { Choice } from "../../ui/bits.tsx";
import { Button } from "../../ui/layout.tsx";
import type { CityState } from "../data.ts";
import { actions, useView, type CameraMode } from "../store.ts";
import { PANEL, Toggle } from "./parts.tsx";

const KEYS = [
  ["W A S D", "Move"], ["Drag", "Look around"], ["Scroll", "Zoom"], ["Q E", "Turn"], ["/", "Search"], ["Esc", "Back to the city"],
] as const;

const MODES: { value: CameraMode; label: string }[] = [{ value: "city", label: "City" }, { value: "street", label: "Street" }];

export function CameraBar({ state }: { state: CityState }) {
  const [help, setHelp] = useState(false);
  const view = useView((v) => v);
  const { follow, selected } = view;
  // The CEO's own panel has the same buttons, so they are shown here only when that panel is not open.
  const elsewhere = follow && selected && !(selected.type === "ceo" && selected.id === follow.id);
  const name = state.ceos.find((c) => c.id === follow?.id)?.name ?? "a CEO";
  return (
    <div
      className="relative flex flex-col items-center gap-2"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !help) return;
        event.preventDefault();
        setHelp(false);
      }}
    >
      {help && (
        <dl id="world-keys" aria-label="Keys" className={`${PANEL} grid grid-cols-[auto_auto] gap-x-5 gap-y-1 px-3 py-2 text-sm`}>
          {KEYS.map(([key, what]) => (
            <div key={key} className="contents">
              <dt className="font-semibold">{key}</dt>
              <dd className="text-muted">{what}</dd>
            </div>
          ))}
        </dl>
      )}
      {elsewhere && (
        <div className={`${PANEL} flex items-center gap-3 py-1.5 pr-1.5 pl-3 text-sm`}>
          Following {name}
          <Button onClick={actions.stopFollowing}>Stop following</Button>
        </div>
      )}
      <p aria-live="polite" className="sr-only">{follow ? `Following ${name}` : ""}</p>
      <div role="group" aria-label="Camera" className={`${PANEL} flex items-center gap-4 px-3 py-1`}>
        <Choice label="View" value={view.mode} options={MODES} onChange={(mode) => mode !== "follow" && actions.setMode(mode)} />
        <span aria-hidden className="h-5 w-px bg-line-strong" />
        <Toggle pressed={view.labels} onClick={actions.toggleLabels}>Labels</Toggle>
        <Toggle pressed={view.quality === "high"} onClick={() => actions.setQuality(view.quality === "high" ? "low" : "high")}>High quality</Toggle>
        <button
          type="button"
          aria-label="Keys"
          aria-expanded={help}
          aria-controls={help ? "world-keys" : undefined}
          onClick={() => setHelp(!help)}
          className="px-1.5 py-1 text-muted hover:text-ink aria-expanded:text-ink"
        >
          ?
        </button>
      </div>
    </div>
  );
}
