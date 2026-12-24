import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useSyncExternalStore, type ReactNode } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { ApiError, type Schema } from "../api/client.ts";
import { useCommand, useSession, useStatus } from "../api/hooks.ts";
import { useLiveState } from "../api/live.tsx";
import { decimal, hour } from "../lib/format.ts";
import { Status, TextLink } from "./bits.tsx";
import { Button } from "./layout.tsx";

const PAGES = [
  ["/", "Overview"],
  ["/world", "3D world"],
  ["/companies", "Companies"],
  ["/ceos", "CEOs"],
  ["/economy", "Economy"],
  ["/marketplace", "Marketplace"],
  ["/news", "News"],
  ["/leaderboard", "Leaderboard"],
  ["/timeline", "Timeline"],
  ["/agents", "Agent activity"],
  ["/settings", "Settings"],
] as const;

/** What the engine does in each hour of the daily cycle (docs/INTERFACES.md). */
export function phase(h: number): string {
  if (h === 0) return "World events and demand";
  if (h < 5) return "Night";
  if (h === 5) return "Company reports";
  if (h === 6) return "CEO decisions";
  if (h < 8) return "Production";
  if (h < 22) return "Shops open";
  return h === 22 ? "Payroll, costs and tax" : "Closing the books";
}

/** The virtual day as 24 cells. Shop hours are taller, the last completed hour is lit. */
export function DayClock({ status }: { status: Schema<"WorldStatus"> }) {
  const started = status.current_tick >= 0;
  return (
    <div className="min-w-0 flex-1 basis-80">
      <p className="flex flex-wrap items-baseline gap-x-3">
        <span className="wide text-lg font-semibold tabular-nums">
          Day {status.day}, {hour(status.hour)}
        </span>
        <span className="text-sm text-muted">{started ? phase(status.hour) : "Not started"}</span>
      </p>
      <div aria-hidden className="mt-1.5 flex h-3 max-w-xl items-end gap-0.5">
        {Array.from({ length: 24 }, (_, h) => {
          const open = h >= 8 && h < 22;
          const tone = !started || h > status.hour ? "bg-line" : h === status.hour ? "bg-amber" : "bg-rest";
          return <span key={h} className={`flex-1 ${open ? "h-3" : "h-1.5"} ${tone}`} />;
        })}
      </div>
    </div>
  );
}

const SPEEDS = [1, 6, 24, 60, 240, 1440];

export function Controls({ status }: { status: Schema<"WorldStatus"> }) {
  const run = useCommand("POST", status.current_tick < 0 ? "/simulation/start" : "/simulation/resume");
  const pause = useCommand("POST", "/simulation/pause");
  const step = useCommand<{ hours: number }>("POST", "/simulation/step");
  const speed = useCommand<{ speed: number }>("POST", "/simulation/speed");
  const busy = [run, pause, step, speed].some((c) => c.isPending);
  // Only the newest command counts: an earlier failure says nothing once a later one succeeded.
  const failure = [run, pause, step, speed].reduce((a, b) => (b.submittedAt > a.submittedAt ? b : a)).error;
  const running = status.status === "running";
  const speeds = SPEEDS.includes(status.speed) ? SPEEDS : [...SPEEDS, status.speed].sort((a, b) => a - b);

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        {running ? (
          <Button disabled={busy} onClick={() => pause.mutate()}>Pause</Button>
        ) : (
          <Button tone="primary" disabled={busy} onClick={() => run.mutate()}>{status.current_tick < 0 ? "Start" : "Resume"}</Button>
        )}
        <Button disabled={busy || status.status !== "paused"} onClick={() => step.mutate({ hours: 1 })}>Step 1 hour</Button>
        <Button disabled={busy || status.status !== "paused"} onClick={() => step.mutate({ hours: 24 })}>Step 1 day</Button>
        <label className="flex items-center gap-2 text-sm text-muted">
          Speed
          <select
            aria-label="Simulation speed"
            value={status.speed}
            disabled={busy}
            onChange={(event) => speed.mutate({ speed: Number(event.target.value) })}
            className="h-8 rounded-xs border border-line-strong bg-ground px-2 text-ink"
          >
            {speeds.map((s) => (
              <option key={s} value={s}>
                {decimal(s, Number.isInteger(s) ? 0 : 1)} h per minute
              </option>
            ))}
          </select>
        </label>
      </div>
      {failure && <p role="alert" className="mt-1 text-sm text-down">{failure.message}</p>}
    </div>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return <div role="status" className="border-b border-line bg-raised px-4 py-2 md:px-6"><p className="max-w-prose">{children}</p></div>;
}

function Notices({ status }: { status: Schema<"WorldStatus"> }) {
  if (status.status === "halted") {
    return <Notice><strong>The simulation has halted.</strong> {status.last_error ?? "No reason was recorded."} Resuming retries the same hour.</Notice>;
  }
  if (!status.worker_alive && (status.status === "running" || status.step_requests > 0)) {
    return <Notice><strong>The simulation worker is not running,</strong> so time stands still. Start it with <code>chaos worker</code>.</Notice>;
  }
  return null;
}

/** True while anything on screen could not be refreshed and still shows its previous figures. */
function useOutdated(): boolean {
  const cache = useQueryClient().getQueryCache();
  return useSyncExternalStore(
    useCallback((changed) => cache.subscribe(changed), [cache]),
    () => cache.getAll().some((q) => q.isActive() && q.state.status === "error" && q.state.data !== undefined),
  );
}

function Outdated() {
  return useOutdated() ? <Notice>Some figures could not be refreshed, so this page shows older ones. The next refresh tries again.</Notice> : null;
}

function TopBar({ status }: { status: Schema<"WorldStatus"> }) {
  const live = useLiveState();
  const session = useSession().data;
  return (
    <div className="border-b border-line">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-3 px-4 py-3 md:px-6">
        <DayClock status={status} />
        <div className="flex gap-4 text-sm">
          <Status value={status.status} />
          <Status value={live} label={live === "live" ? "Live" : live === "offline" ? "Reconnecting" : "Connecting"} />
        </div>
        {session?.admin ? <Controls status={status} /> : <span className="text-sm"><TextLink to="/settings">Sign in to control</TextLink></span>}
      </div>
    </div>
  );
}

function Unavailable({ error, retry }: { error: Error; retry: () => void }) {
  const empty = error instanceof ApiError && error.status === 404;
  return (
    <main className="max-w-prose p-6">
      <h1 className="wide text-xl font-semibold">{empty ? "No world exists yet" : "Novara is out of reach"}</h1>
      <p className="mt-2 text-muted">{empty ? "Create one with chaos create-world, or sign in under Settings and create it there." : error.message}</p>
      <Button className="mt-4" onClick={retry}>Try again</Button>
      {empty && <span className="ml-4"><TextLink to="/settings">Open settings</TextLink></span>}
    </main>
  );
}

export function Shell() {
  const status = useStatus();
  const missing = status.error instanceof ApiError && status.error.status === 404;
  const { pathname } = useLocation();
  const settings = pathname === "/settings";
  // The 3D world fills the window and shows the time and the controls itself.
  const immersive = pathname === "/world";
  const pages = useRef<HTMLUListElement>(null);
  useEffect(() => {
    // On a phone the pages are a scrolling row, so bring the current one into view.
    const list = pages.current;
    const current = list?.querySelector<HTMLElement>("[aria-current=page]");
    if (list && current) list.scrollLeft = current.offsetLeft - (list.clientWidth - current.offsetWidth) / 2;
  }, [pathname]);
  return (
    <div className={`flex flex-col md:flex-row ${immersive ? "h-dvh overflow-hidden" : "min-h-dvh"}`}>
      <nav aria-label="Main" className="border-line max-md:border-b md:sticky md:top-0 md:h-dvh md:w-44 md:shrink-0 md:border-r">
        <p className="wide px-4 pt-4 pb-2 text-lg font-bold tracking-wide md:pb-5">NOVARA</p>
        <ul ref={pages} className="relative flex overflow-x-auto md:flex-col">
          {PAGES.map(([to, label]) => (
            <li key={to}>
              <NavLink
                to={to}
                end={to === "/"}
                className="block border-transparent px-4 py-2 whitespace-nowrap text-muted hover:text-ink aria-[current=page]:border-amber aria-[current=page]:text-ink max-md:border-b-2 md:border-l-2 md:py-1.5"
              >
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <p role="note" className="border-b border-line px-4 py-1.5 text-sm text-muted md:px-6">
          Novara is a simulation. Names of real companies are only a backdrop: those companies are not involved, and all prices, sales, news and events are made up.
        </p>
        {status.data && !missing && !immersive && <TopBar status={status.data} />}
        {status.data && !missing && <Notices status={status.data} />}
        {status.data && !missing && <Outdated />}
        {status.error && (missing || !status.data) ? (
          <>
            {!(missing && settings) && <Unavailable error={status.error} retry={() => void status.refetch()} />}
            {missing && settings && <Outlet />}
          </>
        ) : status.data ? (
          immersive ? <div className="relative min-h-0 flex-1"><Outlet /></div> : <Outlet />
        ) : (
          <p className="p-6 text-muted">Loading</p>
        )}
      </div>
    </div>
  );
}
