import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type LiveState = "connecting" | "live" | "offline";
const LiveContext = createContext<LiveState>("connecting");
export const useLiveState = () => useContext(LiveContext);

export interface LiveMessage {
  type: "hello" | "tick" | "agents" | "world" | "resync";
  day_closed?: boolean;
}

/** At most one round of refetching per interval, whatever the simulation speed. */
export const REFRESH_MS = 3000;

export function createRefresher(client: Pick<QueryClient, "invalidateQueries">, hidden: () => boolean = () => document.hidden) {
  const stale = new Set<"hour" | "day" | "fixed">();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let last = -Infinity;

  function flush() {
    timer = undefined;
    if (hidden() || stale.size === 0) return;
    last = Date.now();
    const kinds = [...stale];
    stale.clear();
    for (const kind of kinds) void client.invalidateQueries({ queryKey: [kind] });
  }
  function schedule() {
    if (timer === undefined && !hidden()) timer = setTimeout(flush, Math.max(0, last + REFRESH_MS - Date.now()));
  }
  return {
    receive(message: LiveMessage) {
      if (message.type === "hello") return;
      stale.add("hour");
      if (message.day_closed || message.type === "world" || message.type === "resync") stale.add("day");
      if (message.type === "world" || message.type === "resync") stale.add("fixed");
      schedule();
    },
    /** Call when the tab becomes visible: catches up on what arrived while it was hidden. */
    schedule,
    stop: () => clearTimeout(timer),
  };
}

export function LiveUpdates({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [state, setState] = useState<LiveState>("connecting");

  useEffect(() => {
    const refresher = createRefresher(client);
    let socket: WebSocket | undefined;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    let stopped = false;
    let wasLive = false;

    function connect() {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${location.host}/api/live`);
      socket.onmessage = (event: MessageEvent<string>) => {
        const message = JSON.parse(event.data) as LiveMessage;
        if (message.type === "hello") {
          attempts = 0;
          setState("live");
          if (wasLive) refresher.receive({ type: "resync" });
          wasLive = true;
        }
        refresher.receive(message);
      };
      socket.onclose = () => {
        if (stopped) return;
        setState("offline");
        attempts += 1;
        retry = setTimeout(connect, Math.min(30_000, 1000 * 2 ** (attempts - 1)));
      };
    }

    connect();
    document.addEventListener("visibilitychange", refresher.schedule);
    return () => {
      stopped = true;
      clearTimeout(retry);
      refresher.stop();
      document.removeEventListener("visibilitychange", refresher.schedule);
      socket?.close();
    };
  }, [client]);

  return <LiveContext value={state}>{children}</LiveContext>;
}
