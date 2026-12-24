import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request, type Schema } from "./client.ts";
import { useLiveState } from "./live.tsx";

/**
 * When a query goes out of date:
 * - "hour": after every virtual hour
 * - "day": only when a virtual day closes
 * - "fixed": only when an administrator changes something
 */
export type Freshness = "hour" | "day" | "fixed";

export type Params = Record<string, string | number | boolean | null | undefined>;

export function withParams(path: string, params: Params = {}): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `${path}?${text}` : path;
}

/** Without a live connection, fall back to polling. */
function usePolling(): number | false {
  return useLiveState() === "live" ? false : 15_000;
}

export function useApi<T>(freshness: Freshness, path: string, params?: Params) {
  const url = withParams(path, params);
  return useQuery({
    queryKey: [freshness, url],
    queryFn: ({ signal }) => request<T>(url, { method: "GET", signal }),
    placeholderData: keepPreviousData,
    refetchInterval: usePolling(),
  });
}

interface Page<T> {
  items: T[];
  next_before: number | null;
}

interface Feed<T> extends Page<T> {
  /** Older items were loaded, so a refresh has to keep them. */
  extended?: boolean;
}

/** How many pages a refresh may read to reach the items already on screen. */
export const CATCH_UP_PAGES = 5;

/**
 * Brings a feed up to date by reading only what is new, however much was loaded before. Items never change place, so
 * the older ones are kept. If too much happened in the meantime, the feed starts again from the newest page.
 */
export async function refreshFeed<T extends { id: number }>(
  known: () => Feed<T> | undefined, read: (before: number | null) => Promise<Page<T>>,
): Promise<Feed<T>> {
  const newest = await read(null);
  let fresh = newest;
  for (let pages = 1; ; pages += 1) {
    const old = known();
    const top = old?.items[0]?.id;
    if (!old?.extended || top === undefined || fresh.next_before === null) return fresh;
    const oldest = fresh.items.at(-1)?.id ?? 0;
    if (oldest <= top) return { ...old, items: [...fresh.items, ...old.items.filter((item) => item.id < oldest)] };
    if (pages === CATCH_UP_PAGES) return newest;
    const next = await read(fresh.next_before);
    fresh = { items: [...fresh.items, ...next.items], next_before: next.next_before };
  }
}

/** Newest first. `fetchNextPage` loads older items. */
export function useFeed<T extends { id: number }>(freshness: Freshness, path: string, params?: Params) {
  const client = useQueryClient();
  const url = withParams(path, params);
  const queryKey = [freshness, "feed", url];
  const read = (before: number | null, signal?: AbortSignal) =>
    request<Page<T>>(withParams(path, { ...params, before }), { method: "GET", ...(signal && { signal }) });
  const query = useQuery({
    queryKey,
    queryFn: ({ signal }) => refreshFeed<T>(() => client.getQueryData(queryKey), (before) => read(before, signal)),
    placeholderData: keepPreviousData,
    refetchInterval: usePolling(),
  });
  const older = useMutation({
    mutationFn: async (before: number) => {
      const page = await read(before);
      client.setQueryData<Feed<T>>(queryKey, (now) =>
        // A refresh in the meantime may have moved the end of the feed; then this page no longer fits.
        now?.next_before === before ? { items: [...now.items, ...page.items], next_before: page.next_before, extended: true } : now);
    },
  });
  const before = query.data?.next_before ?? null;
  return {
    ...query,
    items: query.data?.items ?? [],
    hasNextPage: before !== null,
    isFetchingNextPage: older.isPending,
    olderError: older.error,
    fetchNextPage: () => {
      if (before !== null && !query.isPlaceholderData) older.mutate(before);
    },
  };
}

export const useStatus = () => useApi<Schema<"WorldStatus">>("hour", "/world/status");
export const useSession = () => useApi<Schema<"SessionOut">>("fixed", "/auth/session");
export const useCompanies = () => useApi<Schema<"CompanySummary">[]>("hour", "/companies");

/** A change made by the administrator. Everything on screen is refetched afterwards. */
export function useCommand<Body = void>(method: "POST" | "PATCH", path: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Body) => request<unknown>(path, { method, body: body ?? undefined }),
    onSettled: () => client.invalidateQueries(),
  });
}
