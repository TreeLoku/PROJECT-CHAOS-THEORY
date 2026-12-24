import { Link } from "react-router";
import type { Schema } from "../api/client.ts";
import { change, decimal, words } from "../lib/format.ts";

/** A signed change. The sign carries the direction; colour only repeats it. */
export function Change({ value, digits = 1, goodWhenDown = false }: { value: number | null | undefined; digits?: number; goodWhenDown?: boolean }) {
  const n = value ?? 0;
  const good = goodWhenDown ? n < 0 : n > 0;
  const tone = Math.abs(n) < 0.5 * 10 ** -(digits + 2) ? "text-muted" : good ? "text-up" : "text-down";
  return <span className={`tabular-nums ${tone}`}>{change(value, digits)}</span>;
}

/** Colours an amount that can be a loss. */
export function Signed({ value, children }: { value: string | number | null | undefined; children: React.ReactNode }) {
  return <span className={Number(value ?? 0) < 0 ? "text-down" : undefined}>{children}</span>;
}

const TONES: Record<string, string> = {
  active: "bg-up", running: "bg-up", executed: "bg-up", completed: "bg-up", repaid: "bg-up", live: "bg-up",
  distressed: "bg-warn", pending: "bg-warn", thinking: "bg-amber", rejected: "bg-warn",
  bankrupt: "bg-down", halted: "bg-down", failed: "bg-down", defaulted: "bg-down", offline: "bg-down",
};

/** A state, always written out, with a mark beside it. */
export function Status({ value, label }: { value: string; label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span aria-hidden className={`size-2 ${TONES[value] ?? "bg-line-strong"}`} />
      {label ?? words(value)}
    </span>
  );
}

const SOURCES: Record<Schema<"DecisionOut">["source"], { label: string; tone: string }> = {
  ai: { label: "Real AI", tone: "bg-up" },
  mock: { label: "Mock", tone: "bg-line-strong" },
  cached: { label: "Cached", tone: "bg-line-strong" },
  fallback: { label: "Fallback", tone: "bg-warn" },
};

/** Who took a decision: a real model, or something that stands in for it. */
export function Source({ value }: { value: Schema<"DecisionOut">["source"] }) {
  const { label, tone } = SOURCES[value];
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span aria-hidden className={`size-2 ${tone}`} />
      {label}
    </span>
  );
}

const LINK = "underline decoration-line-strong underline-offset-3 hover:decoration-amber";

export function TextLink({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <Link to={to} className={LINK}>
      {children}
    </Link>
  );
}

/** To the 3D world, with this CEO or company selected. */
export function WorldLink({ show, id }: { show: "ceo" | "company"; id: number }) {
  return <TextLink to={`/world?${show}=${id}`}>Find in 3D world</TextLink>;
}

export function CompanyLink({ company }: { company: Pick<Schema<"Ref">, "id" | "name"> }) {
  return <TextLink to={`/companies/${company.id}`}>{company.name}</TextLink>;
}

export function CeoLink({ ceo }: { ceo: Pick<Schema<"Ref">, "id" | "name"> }) {
  return <TextLink to={`/ceos/${ceo.id}`}>{ceo.name}</TextLink>;
}

/** A score on a fixed scale, with the number beside it. */
export function Meter({ value, max = 100, label, digits = 0 }: { value: number; max?: number; label: string; digits?: number }) {
  const share = Math.min(1, Math.max(0, value / max));
  return (
    <span className="flex items-center gap-2">
      <span role="meter" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={max} className="h-1.5 w-full min-w-10 bg-line">
        <span className="block h-full bg-ink/70" style={{ width: `${share * 100}%` }} />
      </span>
      <span className="w-9 shrink-0 text-right tabular-nums">{decimal(value, digits)}</span>
    </span>
  );
}

/** Pick one of a few options. */
export function Choice<T extends string | number>({ label, value, options, onChange }: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className="border-b-2 border-transparent py-1 text-muted hover:text-ink aria-pressed:border-amber aria-pressed:text-ink"
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

const RANGES = [
  { value: 30, label: "30 days" },
  { value: 90, label: "90 days" },
  { value: 365, label: "1 year" },
  { value: 5000, label: "All" },
];

export function RangeChoice({ value, onChange }: { value: number; onChange: (days: number) => void }) {
  return <Choice label="Time range" value={value} options={RANGES} onChange={onChange} />;
}
