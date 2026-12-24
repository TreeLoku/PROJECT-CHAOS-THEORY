import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App.tsx";
import { facts } from "../world/layout/fixture.ts";
import { waiting } from "../ui/decisions.tsx";
import { Lazy } from "../ui/lazy.tsx";
import { togglePick } from "./Leaderboard.tsx";
import { modeText } from "./AgentActivity.tsx";
import { brandRows } from "./Marketplace.tsx";
import { author } from "./News.tsx";
import { fraction } from "./Settings.tsx";

// There is no graphics card in a test; everything around the picture is real.
vi.mock("../world/Scene.tsx", () => ({ Scene: () => null }));

const town = facts(60);
const status = {
  id: 1, name: "Novara", status: "paused", current_tick: -1, day: 1, hour: 0, speed: 1, next_tick_at: null, step_requests: 0,
  last_error: null, worker_heartbeat: null, worker_alive: false, last_closed_day: null,
};
const noUsage = {
  requests: 0, failed: 0, input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, cache_write_tokens: 0, cost_usd: "0", latency_ms: 0,
  assumed_requests: 0, assumed_tokens: 0, assumed_cost_usd: "0",
};
const world = { seed: 7, population: 600, speed: 1, sales_tax_rate: "0.0800", corporate_tax_rate: "0.2000", base_interest_rate: "0.000600" };
const ai = {
  provider: "mock", api_key_configured: false, ceo_model: "a", news_model: "b", ceo_effort: "low", news_effort: "low", ai_news: false, ceo_think_every_days: 1, ai_fallback: "mock",
  max_output_tokens: 1, timeout_seconds: 1, max_attempts: 1, concurrency: 1, daily_token_budget: 1, total_cost_budget_usd: 1,
};

/** Answers of the API for a world in which nothing has happened yet. */
let answers: Record<string, unknown>;
let sent: { method: string; path: string; body: unknown }[];

beforeEach(() => {
  sent = [];
  answers = {
    "/city": {
      tick: -1, day: 1, hour: 0, population: 60, employed: 0, unemployed: 60, active_companies: 0, companies: [], brands: [], ceos: [], purchases: [], deliveries: [], effects: [],
      regions: town.regions.map((r) => ({
        ...r, name: r.key, city: r.key, description: "", population: 12, population_share: 0.2, income_index: 1, rent_index: 1, unemployment: 0, companies: 0, properties: 5, properties_leased: 0,
      })),
      properties: town.properties.map((p) => ({ ...p, name: `Building ${p.id}`, capacity: 5, daily_rent: "35.00", company_id: null, leased_day: null, last_company: null, vacated_day: null, staff: 0 })),
      suppliers: town.suppliers.map((s) => ({ ...s, name: `Supplier ${s.id}`, resource: "Grain", sold_today: 0 })),
    },
    "/city/residents": town.residents.map((r) => ({ ...r, name: `Resident ${r.id}`, employer_id: null, workplace: null, shift_start: null, shift_end: null })),
    "/world/status": status,
    "/auth/session": { admin: false, admin_enabled: true },
    "/world/settings": { world, ai, log_level: "INFO", rate_limit_per_minute: 600, admin_rate_limit_per_minute: 60, admin_enabled: true },
    "/audit": [], "/companies": [], "/ceos": [], "/marketplace": [], "/economy/markets": [], "/economy/resources": [], "/world/regions": [],
    "/companies/history": { stride: 1, points: [] }, "/economy/history": { stride: 1, days: [] },
    "/news": { items: [], next_before: null }, "/events": { items: [], next_before: null },
    "/leaderboard": { day: 1, last_closed_day: null, rows: [] },
    "/economy/overview": {
      day: 1, companies: 12, active_companies: 12, company_capital: "120000.00", company_valuation: "120000.00", cumulative_revenue: "0",
      cumulative_profit: "0", cumulative_gdp: "0", money_supply: "1600000.00", unemployment: 0.14, average_wage: "90.00",
      transactions_today: 0, transaction_volume_today: "0", latest: null, previous: null,
    },
    "/agents/activity": {
      agents: [], decisions_by_status: {}, actions_by_status: {}, usage: [], tokens_today: 0,
      ai: { mode: "mock", provider: "mock", model: "a", think_every_days: 1, fallback: "mock", last_error: null },
      decisions_by_source: { ai: 0, mock: 0, cached: 0, fallback: 0 }, total: noUsage,
      daily_token_budget: 1, total_cost_budget_usd: 1, recent_decisions: [],
    },
  };
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("fetch", vi.fn((url: string, init: RequestInit) => {
    const path = url.replace("/api", "").split("?")[0] ?? "";
    if (init.method !== "GET") {
      sent.push({ method: init.method ?? "", path, body: typeof init.body === "string" ? JSON.parse(init.body) : null });
      return Promise.resolve(new Response(null, { status: 204 }));
    }
    return Promise.resolve(path in answers ? Response.json(answers[path]) : Response.json({ detail: "No world exists yet." }, { status: 404 }));
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});


function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

it.each(["/", "/world", "/companies", "/ceos", "/economy", "/marketplace", "/news", "/leaderboard", "/timeline", "/agents", "/settings"])(
  "%s opens on a world where nothing has happened, without errors", async (path) => {
    const errors = vi.spyOn(console, "error").mockImplementation(() => undefined);
    open(path);
    expect(await screen.findByRole("heading", { level: 1 })).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Loading")).toBeNull());
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText(/^Novara is a simulation/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/NCR/);
    expect(document.body.textContent).not.toMatch(/NaN|undefined|Infinity|\[object/);
    expect(errors).not.toHaveBeenCalled();
  },
);

it("hides the controls from visitors and gives them to the administrator", async () => {
  open("/");
  expect(await screen.findByRole("link", { name: "Sign in to control" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
  cleanup();
  answers["/auth/session"] = { admin: true, admin_enabled: true };
  open("/");
  await userEvent.click(await screen.findByRole("button", { name: "Start" }));
  expect(sent).toEqual([{ method: "POST", path: "/simulation/start", body: null }]);
});

it("says so when time stands still because the worker is down", async () => {
  answers["/world/status"] = { ...status, status: "running", current_tick: 5 };
  open("/");
  expect(await screen.findByText(/worker is not running/)).toBeTruthy();
});

it("resets only after the phrase is typed", async () => {
  answers["/auth/session"] = { admin: true, admin_enabled: true };
  open("/settings");
  const button = await screen.findByRole("button", { name: "Reset world" });
  expect(button).toHaveProperty("disabled", true);
  await userEvent.type(screen.getByLabelText(/to confirm/), "RESET NOVARA");
  await userEvent.click(button);
  expect(sent).toEqual([{ method: "POST", path: "/world/reset", body: { confirm: "RESET NOVARA", seed: null, population: null } }]);
});

it("sends only the rate that was edited", async () => {
  answers["/auth/session"] = { admin: true, admin_enabled: true };
  open("/settings");
  const field = await screen.findByLabelText("Sales tax, %");
  await userEvent.clear(field);
  await userEvent.type(field, "12.5");
  await userEvent.click(screen.getByRole("button", { name: "Save rates" }));
  expect(sent[0]?.body).toEqual({ sales_tax_rate: "0.1250", corporate_tax_rate: null, base_interest_rate: null });
});

it("offers to create a world when there is none", async () => {
  delete answers["/world/status"];
  open("/companies");
  expect(await screen.findByRole("heading", { name: "No world exists yet" })).toBeTruthy();
});

it("keeps each company's colour slot while others come and go", () => {
  expect(togglePick([1, 2, 3, null], 2)).toEqual([1, null, 3, null]);
  expect(togglePick([1, null, 3, null], 9)).toEqual([1, 9, 3, null]);
  expect(togglePick([1, 2, 3, 4], 9)).toEqual([1, 2, 3, 4]);
});

it("turns percentages into exact fractions", () => {
  expect([fraction("8", 4), fraction("0.06", 6), fraction("12.345", 4)]).toEqual(["0.0800", "0.000600", "0.1235"]);
});

const inflated = (day: number) => ({
  day, gdp: "1", consumer_spending: "1", company_revenue: "1", company_profit: "1", company_cash: "1", company_valuation: "1",
  government_cash: "1", household_cash: "1", outstanding_loans: "0", money_supply: "4", average_wage: "1", price_index: 100, inflation: 0,
  growth: 0, unemployment: 0, confidence: 1, active_companies: 12, transactions: 1, resource_prices: {},
});

it("does not report inflation before there is a week to compare with", async () => {
  answers["/economy/overview"] = { ...(answers["/economy/overview"] as object), latest: inflated(7) };
  open("/");
  expect(await screen.findByText("known from day 8")).toBeTruthy();
  cleanup();
  answers["/economy/overview"] = { ...(answers["/economy/overview"] as object), latest: inflated(8) };
  open("/");
  expect(await screen.findByText("price index 100.0")).toBeTruthy();
});

it("says when a chart leaves days out", async () => {
  answers["/economy/history"] = { stride: 3, days: [inflated(4), inflated(7), inflated(10)] };
  open("/");
  expect(await screen.findByText("1 in every 3 days shown")).toBeTruthy();
});

it("keeps a rate that was typed while another one was being saved", async () => {
  answers["/auth/session"] = { admin: true, admin_enabled: true };
  open("/settings");
  const sales = await screen.findByLabelText("Sales tax, %");
  await userEvent.clear(sales);
  await userEvent.type(sales, "9");
  const answer = fetch;
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (init.method === "GET") await held;
    return answer(url, init);
  });
  await userEvent.click(screen.getByRole("button", { name: "Save rates" }));
  const corporate = screen.getByLabelText("Corporate tax, %");
  await userEvent.clear(corporate);
  await userEvent.type(corporate, "33");
  answers["/world/settings"] = { ...(answers["/world/settings"] as object), world: { ...world, sales_tax_rate: "0.0900" } };
  release();
  expect(await screen.findByText("Rates saved.")).toBeTruthy();
  await waitFor(() => expect(screen.getByRole("button", { name: "Save rates" })).toHaveProperty("disabled", false));
  expect(screen.getByLabelText("Corporate tax, %")).toHaveProperty("value", "33");
  await userEvent.click(screen.getByRole("button", { name: "Save rates" }));
  expect(sent.at(-1)?.body).toEqual({ sales_tax_rate: null, corporate_tax_rate: "0.3300", base_interest_rate: null });
});

it("drops the error of an earlier control once a later one works", async () => {
  answers["/auth/session"] = { admin: true, admin_enabled: true };
  const answer = fetch;
  vi.stubGlobal("fetch", (url: string, init: RequestInit) =>
    url.endsWith("/simulation/step") ? Promise.resolve(Response.json({ detail: "Too many steps." }, { status: 409 })) : answer(url, init));
  open("/");
  await userEvent.click(await screen.findByRole("button", { name: "Step 1 hour" }));
  expect(await screen.findByText("Too many steps.")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Start" }));
  await waitFor(() => expect(screen.queryByText("Too many steps.")).toBeNull());
});

it("says so when figures on screen could not be refreshed", async () => {
  const client = open("/companies");
  await screen.findByRole("heading", { level: 1, name: "Companies" });
  await waitFor(() => expect(screen.queryByText("Loading")).toBeNull());
  expect(screen.queryByText(/could not be refreshed/)).toBeNull();
  const answer = fetch;
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json({ detail: "Too many requests." }, { status: 429 })));
  void client.invalidateQueries();
  expect(await screen.findByText(/could not be refreshed/)).toBeTruthy();
  vi.stubGlobal("fetch", answer);
  void client.invalidateQueries();
  await waitFor(() => expect(screen.queryByText(/could not be refreshed/)).toBeNull());
});

it("names the newswire as author and says when an AI rewrote the article", () => {
  expect(author({ author: "template" })).toBe("Novara Newswire");
  expect(author({ author: "anthropic" })).toBe("Novara Newswire, rewritten by AI");
});

it("lists the unnamed brands only where they sold something or no brand has a name", () => {
  const brand = { id: 7, name: "A", price: "5.00", units: 2, revenue: "10.00" };
  const names = (brands: (typeof brand)[], other_brands_revenue: string) => brandRows({ brands, other_brands_revenue }).map((b) => b.name);
  expect(names([brand], "0.00")).toEqual(["A"]);
  expect(names([brand], "3.00")).toEqual(["A", "Other established brands"]);
  expect(names([], "0.00")).toEqual(["Other established brands"]);
});

const decision = (id: number, source: string, usage: object | null) => ({
  id, source, usage, day: id, status: "executed", decision_type: "hold", reasoning_summary: `Reason ${id}`, expected_outcome: "", risk_assessment: "low",
  provider: "mock", model: source === "ai" ? "claude-x" : "strategist-1", error: null, latency_ms: 0, outcome_score: null, outcome_summary: null,
  created_at: "2026-01-01T00:00:00Z", actions: [], ceo: { id: 1, name: "Ada", archetype: "x" }, company: { id: 1, name: "Co", status: "active" },
});

it("never lets a stand-in pass for a real model", async () => {
  const used = { ...noUsage, provider: "anthropic", model: "claude-x", requests: 1, input_tokens: 1200, output_tokens: 340, cost_usd: "0.0116", latency_ms: 8400 };
  const lost = { ...used, failed: 1, input_tokens: 0, output_tokens: 0, cost_usd: "0", assumed_requests: 1, assumed_tokens: 21000, assumed_cost_usd: "0.5" };
  answers["/agents/activity"] = {
    ...(answers["/agents/activity"] as object), decisions_by_source: { ai: 1, mock: 1, cached: 1, fallback: 1 },
    recent_decisions: [decision(1, "ai", used), decision(2, "mock", null), decision(3, "cached", null), decision(4, "fallback", lost)],
  };
  open("/agents");
  const text = async (id: number) => (await screen.findByText(`Reason ${id}`)).closest("article")?.textContent ?? "";
  expect(await text(1)).toContain("Decided by claude-x through the Anthropic API. 1 request, processing time 8.4 s. Tokens: 1,200 in, 340 out. Estimated cost $0.0116.");
  for (const id of [2, 3]) {
    expect(await text(id)).toContain("Tokens and API cost: not applicable.");
    expect(await text(id)).not.toMatch(/claude|\$/);
  }
  expect(await text(4)).toContain("gave no usable answer, so the configured fallback applied");
  expect(await text(4)).toContain("up to 21,000 tokens and $0.5000 assumed for the budget");
  expect(await text(4)).not.toContain("Estimated cost");
});

it("says at the top who decides now", () => {
  const ai = { provider: "anthropic", model: "claude-x", think_every_days: 3, fallback: "hold", last_error: "rate limited" };
  expect(modeText({ ...ai, mode: "mock" }).title).toContain("No real AI is active");
  expect(modeText({ ...ai, mode: "no_key" }).title).toBe("Real AI is configured, but no key is set.");
  expect(modeText({ ...ai, mode: "budget_reached" }).title).toBe("The AI budget is reached.");
  expect(modeText({ ...ai, mode: "failing" }).text).toBe("Last error: rate limited. CEOs without an answer change nothing that day.");
  expect(modeText({ ...ai, mode: "active" }).text).toContain("once per 3 virtual days");
});

it("gives the 3D world the whole window and keeps the menu", async () => {
  open("/world");
  expect(await screen.findByRole("heading", { level: 1, name: "3D world" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "3D world" }).getAttribute("aria-current")).toBe("page");
  expect(screen.queryByText("Sign in to control")).toBeNull();
  await userEvent.click(screen.getByRole("link", { name: "Economy" }));
  expect(await screen.findByText("Sign in to control")).toBeTruthy();
});

it("keeps the menu when a page breaks", () => {
  vi.spyOn(console, "error").mockImplementation(() => undefined);
  const Broken = () => { throw new Error("no WebGL"); };
  render(<Lazy><Broken /></Lazy>);
  expect(screen.getByRole("alert").textContent).toContain("This page could not be shown");
});

it("says when a pending talk is decided", () => {
  const visit = { start_tick: 24 + 14, end_tick: 24 + 15, status: "planned" as const };
  expect(waiting({ status: "pending", visit })).toBe("The visit starts at 14:00. It is decided when it ends at 15:00.");
  expect(waiting({ status: "pending", visit: { ...visit, status: "under_way" } })).toContain("going on now");
  expect(waiting({ status: "executed", visit })).toBeNull();
});
