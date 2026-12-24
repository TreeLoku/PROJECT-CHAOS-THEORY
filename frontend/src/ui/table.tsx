import { useState, type ReactNode } from "react";

export interface Column<Row> {
  header: string;
  cell: (row: Row, index: number) => ReactNode;
  /** Makes the column sortable. Nulls always go last. */
  sort?: (row: Row) => number | string | null | undefined;
  /** Numbers are right-aligned with equal-width digits. */
  numeric?: boolean;
  className?: string;
}

interface Sort {
  header: string;
  descending: boolean;
}

export function sortRows<Row>(rows: Row[], columns: Column<Row>[], sort: Sort | null): Row[] {
  const key = columns.find((column) => column.header === sort?.header)?.sort;
  if (!sort || !key) return rows;
  const direction = sort.descending ? -1 : 1;
  return rows
    .map((row) => ({ row, value: key(row) ?? null }))
    .sort((a, b) => {
      if (a.value === null || b.value === null) return Number(a.value === null) - Number(b.value === null);
      if (typeof a.value === "string" || typeof b.value === "string") return direction * String(a.value).localeCompare(String(b.value));
      return direction * (a.value - b.value);
    })
    .map((item) => item.row);
}

export function Table<Row>({ label, rows, columns, rowKey, initialSort = null, compact = false }: {
  /** Describes the table to screen readers. */
  label: string;
  rows: Row[];
  columns: Column<Row>[];
  rowKey: (row: Row) => string | number;
  initialSort?: Sort | null;
  compact?: boolean;
}) {
  const [sort, setSort] = useState<Sort | null>(initialSort);
  const pad = compact ? "py-1" : "py-2";
  return (
    <div className="overflow-x-auto">
      <table aria-label={label} className="w-full border-collapse">
        <thead>
          <tr className="narrow border-b border-line-strong text-left text-sm text-muted">
            {columns.map((column) => {
              const active = sort?.header === column.header;
              return (
                <th
                  key={column.header}
                  scope="col"
                  aria-sort={active ? (sort.descending ? "descending" : "ascending") : undefined}
                  className={`px-3 pb-1.5 align-bottom first:pl-4 last:pr-4 md:first:pl-6 md:last:pr-6 ${column.numeric ? "text-right" : ""}`}
                >
                  {column.sort ? (
                    <button
                      type="button"
                      className={`hover:text-ink ${column.numeric ? "text-right" : "text-left"} ${active ? "text-ink" : ""}`}
                      onClick={() => setSort({ header: column.header, descending: active ? !sort.descending : Boolean(column.numeric) })}
                    >
                      {column.header}
                      {active && <span aria-hidden> {sort.descending ? "↓" : "↑"}</span>}
                    </button>
                  ) : (
                    column.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {sortRows(rows, columns, sort).map((row, index) => (
            <tr key={rowKey(row)} className="border-b border-line last:border-0 hover:bg-raised">
              {columns.map((column) => (
                <td
                  key={column.header}
                  className={`px-3 align-top first:pl-4 last:pr-4 md:first:pl-6 md:last:pr-6 ${pad} ${column.numeric ? "text-right whitespace-nowrap tabular-nums" : ""} ${column.className ?? ""}`}
                >
                  {column.cell(row, index)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
