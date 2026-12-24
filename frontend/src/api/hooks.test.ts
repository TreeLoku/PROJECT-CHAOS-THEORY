import { expect, it } from "vitest";
import { CATCH_UP_PAGES, refreshFeed } from "./hooks.ts";

type Known = Parameters<typeof refreshFeed<{ id: number }>>[0];

/** A feed of ids `newest` down to 1, ten to a page. */
function server(newest: number) {
  const reads: (number | null)[] = [];
  const read = (before: number | null) => {
    reads.push(before);
    const top = before === null ? newest : before - 1;
    const items = Array.from({ length: Math.min(10, top) }, (_, i) => ({ id: top - i }));
    return Promise.resolve({ items, next_before: top > 10 ? top - 9 : null });
  };
  return { reads, read };
}
const down = (from: number, to: number) => Array.from({ length: from - to + 1 }, (_, i) => ({ id: from - i }));
const extended: Known = () => ({ items: down(100, 41), next_before: 41, extended: true });

it("refreshes a long feed with one request and keeps what was loaded", async () => {
  const { reads, read } = server(104);
  expect(await refreshFeed(extended, read)).toEqual({ items: down(104, 41), next_before: 41, extended: true });
  expect(reads).toEqual([null]);
});

it("fills the gap when more than a page is new", async () => {
  const { reads, read } = server(125);
  expect(await refreshFeed(extended, read)).toEqual({ items: down(125, 41), next_before: 41, extended: true });
  expect(reads).toHaveLength(3);
});

it("starts again from the newest page when too much is new", async () => {
  const { reads, read } = server(900);
  expect(await refreshFeed(extended, read)).toEqual({ items: down(900, 891), next_before: 891 });
  expect(reads).toHaveLength(CATCH_UP_PAGES);
});

it("shows only the newest page while nothing older was asked for", async () => {
  const { reads, read } = server(104);
  expect(await refreshFeed(() => ({ items: down(100, 91), next_before: 91 }), read)).toEqual({ items: down(104, 95), next_before: 95 });
  expect(reads).toHaveLength(1);
});
