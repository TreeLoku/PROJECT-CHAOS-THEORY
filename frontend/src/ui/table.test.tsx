import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import { Table, type Column } from "./table.tsx";

interface Row {
  name: string;
  share: number | null;
}
const rows: Row[] = [{ name: "Beta", share: 0.2 }, { name: "Alpha", share: null }, { name: "Gamma", share: 0.5 }];
const columns: Column<Row>[] = [
  { header: "Name", cell: (r) => r.name, sort: (r) => r.name },
  { header: "Share", cell: (r) => r.share ?? "none", sort: (r) => r.share, numeric: true },
];
const names = () => screen.getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell")[0]?.textContent);

afterEach(cleanup);

it("sorts by a column in both directions and keeps missing values last", async () => {
  render(<Table label="t" rows={rows} columns={columns} rowKey={(r) => r.name} />);
  expect(names()).toEqual(["Beta", "Alpha", "Gamma"]);
  await userEvent.click(screen.getByRole("button", { name: "Share" }));
  expect(names()).toEqual(["Gamma", "Beta", "Alpha"]);
  expect(screen.getByRole("columnheader", { name: /Share/ }).getAttribute("aria-sort")).toBe("descending");
  await userEvent.click(screen.getByRole("button", { name: /Share/ }));
  expect(names()).toEqual(["Beta", "Gamma", "Alpha"]);
  await userEvent.click(screen.getByRole("button", { name: "Name" }));
  expect(names()).toEqual(["Alpha", "Beta", "Gamma"]);
});
