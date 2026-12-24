import { useEffect, useMemo, useRef, useState } from "react";
import type { CityState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { goToCeo, goToCompany, goToDistrict, goToPlace } from "./go.ts";
import { isTyping } from "./keys.ts";
import { PANEL } from "./parts.tsx";
import { find, searchIndex, type Target } from "./search.ts";

export function Search({ state, city, now, onChoose }: { state: CityState; city: City; now: () => number; onChoose?: () => void }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const index = useMemo(() => searchIndex(state), [state]);
  const found = useMemo(() => find(index, query), [index, query]);
  const showing = open && query.trim() !== "";
  // The list can shrink when the world moves on by an hour.
  const at = Math.min(active, found.length - 1);

  useEffect(() => {
    const focus = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || isTyping(event.target)) return;
      event.preventDefault();
      input.current?.focus();
    };
    window.addEventListener("keydown", focus);
    return () => window.removeEventListener("keydown", focus);
  }, []);

  function choose(target: Target) {
    if (target.type === "place") goToPlace(city, target.id);
    else if (target.type === "district") goToDistrict(city, target.id);
    else if (target.type === "ceo") {
      const ceo = state.ceos.find((c) => c.id === target.id);
      if (ceo) goToCeo(state, city, ceo, now());
    } else {
      const company = state.companies.find((c) => c.id === target.id);
      if (company) goToCompany(state, city, company, now());
    }
    setQuery("");
    setOpen(false);
    // Hands the keyboard back to the city, so that WASD works at once.
    input.current?.blur();
    onChoose?.();
  }

  function onKeyDown(event: React.KeyboardEvent) {
    if (event.key === "Escape") {
      if (showing) setOpen(false);
      else {
        setQuery("");
        input.current?.blur();
      }
    } else if (event.key === "Enter" && showing) {
      const entry = found[at];
      if (entry) choose(entry.target);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      setOpen(true);
      if (showing && found.length) setActive((at + (event.key === "ArrowDown" ? 1 : found.length - 1)) % found.length);
    } else return;
    event.preventDefault();
  }

  return (
    <div className={`${PANEL} relative`} role="search">
      <input
        ref={input}
        type="text"
        role="combobox"
        aria-label="Search CEOs, companies, suppliers and places"
        aria-expanded={showing}
        aria-controls="world-search-results"
        aria-autocomplete="list"
        aria-activedescendant={showing && found[at] ? `world-search-${at}` : undefined}
        autoComplete="off"
        spellCheck={false}
        placeholder="Search the city, or press /"
        value={query}
        onChange={(event) => { setQuery(event.target.value); setOpen(true); setActive(0); }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
        className="block h-9 w-full bg-transparent px-3 placeholder:text-muted"
      />
      {showing && (
        <div className="absolute inset-x-[-1px] top-full z-10 max-h-80 overflow-y-auto border border-line-strong bg-ground">
          <ul id="world-search-results" role="listbox" aria-label="Search results">
            {found.map((entry, i) => (
              <li
                key={entry.key}
                id={`world-search-${i}`}
                role="option"
                aria-selected={i === at}
                // Keeps the focus in the field, so the list is still there when the click arrives.
                onMouseDown={(event) => event.preventDefault()}
                onMouseMove={() => setActive(i)}
                onClick={() => choose(entry.target)}
                className="cursor-pointer border-l-2 border-transparent px-3 py-1.5 aria-selected:border-amber aria-selected:bg-raised"
              >
                <span className="block truncate">{entry.label}</span>
                <span className="narrow block truncate text-sm text-muted">{entry.detail}</span>
              </li>
            ))}
          </ul>
          {found.length === 0 && <p role="status" className="px-3 py-2 text-muted">Nothing found for “{query.trim()}”.</p>}
        </div>
      )}
    </div>
  );
}
