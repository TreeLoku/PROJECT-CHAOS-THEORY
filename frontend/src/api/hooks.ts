import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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

/** Newest first. `fetchNextPage` loads older items. */
export function useFeed<T>(freshness: Freshness, path: string, params?: Params) {
  const query = useInfiniteQuery({
    queryKey: [freshness, "feed", withParams(path, params)],
    queryFn: ({ pageParam, signal }) =>
      request<Page<T>>(withParams(path, { ...params, before: pageParam }), { method: "GET", signal }),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.next_before,
    placeholderData: keepPreviousData,
    refetchInterval: usePolling(),
  });
  return { ...query, items: query.data?.pages.flatMap((page) => page.items) ?? [] };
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
