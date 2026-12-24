import { useState, type FormEvent, type ReactNode } from "react";
import type { Schema } from "../api/client.ts";
import { useApi, useCommand, useSession } from "../api/hooks.ts";
import { count, decimal, words } from "../lib/format.ts";
import { Button, Empty, Facts, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table } from "../ui/table.tsx";

const FIELD = "h-8 w-full rounded-xs border border-line-strong bg-ground px-2 text-ink";

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm text-muted">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-sm text-muted">{hint}</span>}
    </label>
  );
}

function Outcome({ command, done }: { command: { error: Error | null; isSuccess: boolean }; done?: string }) {
  if (command.error) return <p role="alert" className="text-sm text-down">{command.error.message}</p>;
  return command.isSuccess && done ? <p role="status" className="text-sm text-up">{done}</p> : null;
}

function SignIn({ enabled }: { enabled: boolean }) {
  const [token, setToken] = useState("");
  const login = useCommand<{ token: string }>("POST", "/auth/login");
  if (!enabled) {
    return <Empty>Controls are switched off. Set CHAOS_ADMIN_TOKEN to at least 12 characters where the API runs, and restart it to switch them on.</Empty>;
  }
  return (
    <form
      className="max-w-sm space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        login.mutate({ token });
      }}
    >
      <Field label="Administrator token" hint="The value of CHAOS_ADMIN_TOKEN. Watching needs no sign-in.">
        <input type="password" autoComplete="current-password" required value={token} onChange={(e) => setToken(e.target.value)} className={FIELD} />
      </Field>
      <Button type="submit" tone="primary" disabled={login.isPending}>Sign in</Button>
      <Outcome command={login} />
    </form>
  );
}

function SpeedForm({ speed }: { speed: number }) {
  const [draft, setDraft] = useState<string | null>(null);
  const value = draft ?? String(speed);
  const save = useCommand<{ speed: number }>("POST", "/simulation/speed");
  const minutes = 24 / Number(value);
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({ speed: Number(value) }, { onSuccess: () => setDraft((now) => (now === value ? null : now)) });
      }}
    >
      <Field label="Speed, virtual hours per real minute" hint={Number.isFinite(minutes) && minutes > 0 ? `A virtual day takes ${minutes < 1 ? `${decimal(minutes * 60, 1)} seconds` : `${decimal(minutes, 1)} minutes`}.` : undefined}>
        <input type="number" min={0.1} max={6000} step="any" required value={value} onChange={(e) => setDraft(e.target.value)} className={FIELD} />
      </Field>
      <Button type="submit" disabled={save.isPending || draft === null}>Save speed</Button>
      <Outcome command={save} done="Speed saved." />
    </form>
  );
}

/** Percentages on screen, exact decimal fractions on the wire. */
export function fraction(percentage: string, digits: number): string {
  return (Number(percentage) / 100).toFixed(digits);
}
const asPercentage = (value: string) => String(Number((Number(value) * 100).toFixed(4)));

function PolicyForm({ world }: { world: Schema<"WorldSettings"> }) {
  // Only what was typed is kept here, so a rate changed by the government in the meantime is not sent back.
  const [draft, setDraft] = useState<{ sales?: string; corporate?: string; interest?: string }>({});
  const sales = draft.sales ?? asPercentage(world.sales_tax_rate);
  const corporate = draft.corporate ?? asPercentage(world.corporate_tax_rate);
  const interest = draft.interest ?? asPercentage(world.base_interest_rate);
  const save = useCommand<Schema<"SettingsPatch">>("PATCH", "/world/settings");

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(
      {
        sales_tax_rate: draft.sales === undefined ? null : fraction(sales, 4),
        corporate_tax_rate: draft.corporate === undefined ? null : fraction(corporate, 4),
        base_interest_rate: draft.interest === undefined ? null : fraction(interest, 6),
      },
      {
        // Something typed while the save was running has not been saved yet, so it stays.
        onSuccess: () => setDraft((now) => Object.fromEntries(Object.entries(now).filter(([key, typed]) => typed !== draft[key as keyof typeof draft]))),
      },
    );
  }
  return (
    <form className="space-y-3" onSubmit={submit}>
      <Field label="Sales tax, %">
        <input type="number" min={0} max={50} step={0.01} required value={sales} onChange={(e) => setDraft({ ...draft, sales: e.target.value })} className={FIELD} />
      </Field>
      <Field label="Corporate tax, %">
        <input type="number" min={0} max={90} step={0.01} required value={corporate} onChange={(e) => setDraft({ ...draft, corporate: e.target.value })} className={FIELD} />
      </Field>
      <Field label="Base interest rate, % per virtual day" hint="Rates apply from the next virtual hour.">
        <input type="number" min={0} max={5} step={0.0001} required value={interest} onChange={(e) => setDraft({ ...draft, interest: e.target.value })} className={FIELD} />
      </Field>
      <Button type="submit" disabled={save.isPending || Object.keys(draft).length === 0}>Save rates</Button>
      <Outcome command={save} done="Rates saved." />
    </form>
  );
}

const PHRASE = "RESET NOVARA";

function ResetForm() {
  const [confirm, setConfirm] = useState("");
  const [seed, setSeed] = useState("");
  const [population, setPopulation] = useState("");
  const reset = useCommand<Schema<"ResetIn">>("POST", "/world/reset");
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        reset.mutate(
          { confirm, seed: seed === "" ? null : Number(seed), population: population === "" ? null : Number(population) },
          { onSuccess: () => setConfirm("") },
        );
      }}
    >
      <p className="max-w-prose text-muted">
        Archives this world and starts a new one on day 1. The old history stays in the database but no longer shows here.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Seed" hint="Empty picks one at random.">
          <input type="number" min={0} max={Number.MAX_SAFE_INTEGER} step={1} value={seed} onChange={(e) => setSeed(e.target.value)} className={FIELD} />
        </Field>
        <Field label="Population" hint="60 to 20,000. Empty keeps the current size.">
          <input type="number" min={60} max={20000} step={1} value={population} onChange={(e) => setPopulation(e.target.value)} className={FIELD} />
        </Field>
      </div>
      <Field label={`Type ${PHRASE} to confirm`}>
        <input value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" className={FIELD} />
      </Field>
      <Button type="submit" tone="danger" disabled={confirm !== PHRASE || reset.isPending}>{reset.isPending ? "Creating the new world" : "Reset world"}</Button>
      <Outcome command={reset} done="A new world is ready, paused at day 1." />
    </form>
  );
}

/** The most the API returns. */
const MOST_AUDITS = 200;

function AuditTrail() {
  const audit = useApi<Schema<"AuditOut">[]>("fixed", "/audit", { limit: MOST_AUDITS });
  return (
    <Pane title="Administrator log" note={`Controls used on this world, newest first${(audit.data?.length ?? 0) < MOST_AUDITS ? "" : `. Only the last ${MOST_AUDITS} are shown`}.`} flush>
      <Loaded query={audit}>
        {(rows) =>
          rows.length ? (
            <Table
              label="Administrator log" rows={rows} rowKey={(r) => r.id}
              columns={[
                { header: "Time", cell: (r) => new Date(r.at).toLocaleString("en-GB"), className: "whitespace-nowrap tabular-nums" },
                { header: "Action", cell: (r) => words(r.action.replaceAll(".", " ")) },
                { header: "Details", cell: (r) => Object.entries(r.detail).map(([k, v]) => `${words(k).toLowerCase()}: ${String(v)}`).join(", ") || "\u2013" },
              ]}
            />
          ) : (
            <div className="px-4 md:px-6"><Empty>No controls used yet.</Empty></div>
          )
        }
      </Loaded>
    </Pane>
  );
}

function Configuration({ settings }: { settings: Schema<"SettingsOut"> }) {
  const { ai, world } = settings;
  return (
    <Panes columns="lg:grid-cols-2">
      <Pane title="AI provider" note="Set through environment variables where the API and worker run.">
        <Facts
          items={[
            ["Provider", ai.provider === "mock" ? "Mock strategist (offline, no cost)" : words(ai.provider)],
            ["API key", ai.api_key_configured ? "Configured" : "Not configured"],
            ["New AI decision", ai.ceo_think_every_days === 1 ? "Every virtual day" : `Every ${ai.ceo_think_every_days} virtual days`],
            ["When AI fails", ai.ai_fallback === "hold" ? "The CEO changes nothing" : "The offline strategist decides"],
            ["CEO model", `${ai.ceo_model}, ${ai.ceo_effort} effort`],
            ["News model", ai.ai_news ? `${ai.news_model}, ${ai.news_effort} effort` : "Off, articles use templates"],
            ["Token budget per virtual day", count(ai.daily_token_budget)],
            ["Cost budget per world", `$${ai.total_cost_budget_usd.toFixed(2)}`],
            ["Longest answer", `${count(ai.max_output_tokens)} tokens`],
            ["Attempts and timeout", `${ai.max_attempts} tries, ${ai.timeout_seconds} s each`],
            ["CEOs asked at once", count(ai.concurrency)],
          ]}
        />
      </Pane>
      <Pane title="World and API">
        <Facts
          items={[
            ["Seed", String(world.seed)],
            ["Population", count(world.population)],
            ["Log level", settings.log_level],
            ["Requests per minute, reading", count(settings.rate_limit_per_minute)],
            ["Requests per minute, controls", count(settings.admin_rate_limit_per_minute)],
            ["API description (OpenAPI)", <a key="docs" href="/api/openapi.json" className="underline decoration-line-strong underline-offset-3 hover:decoration-amber">Open</a>],
          ]}
        />
      </Pane>
    </Panes>
  );
}

export function Settings() {
  const session = useSession();
  const settings = useApi<Schema<"SettingsOut">>("hour", "/world/settings");
  const logout = useCommand("POST", "/auth/logout");
  const admin = session.data?.admin ?? false;
  const world = settings.data?.world;

  return (
    <Page title="Settings" actions={admin && <Button onClick={() => logout.mutate()}>Sign out</Button>}>
      {!admin && (
        <Panes>
          <Pane title="Sign in to control the simulation">
            <Loaded query={session}>{(data) => <SignIn enabled={data.admin_enabled} />}</Loaded>
          </Pane>
        </Panes>
      )}
      {admin && (
        <Panes columns="lg:grid-cols-3">
          {world && (
            <>
              <Pane title="Simulation speed"><SpeedForm speed={world.speed} /></Pane>
              <Pane title="Government and central bank"><PolicyForm world={world} /></Pane>
            </>
          )}
          <Pane title={world ? "Reset world" : "Create a world"}><ResetForm /></Pane>
        </Panes>
      )}
      {settings.data && <Configuration settings={settings.data} />}
      {admin && world && <Panes><AuditTrail /></Panes>}
    </Page>
  );
}
