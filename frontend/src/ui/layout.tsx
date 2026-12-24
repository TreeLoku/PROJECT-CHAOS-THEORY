import type { UseQueryResult } from "@tanstack/react-query";
import { useEffect, type ReactNode } from "react";

/** A page: one heading, then panes. */
export function Page({ title, note, actions, children }: { title: string; note?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  useEffect(() => {
    document.title = `${title} | Novara`;
  }, [title]);
  return (
    <main className="min-w-0 flex-1 pb-16">
      <header className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3 px-4 pt-6 pb-4 md:px-6">
        <div className="min-w-0">
          <h1 className="wide text-xl font-semibold">{title}</h1>
          {note && <div className="mt-1 max-w-prose text-muted">{note}</div>}
        </div>
        {actions}
      </header>
      {children}
    </main>
  );
}

/** Panes side by side, separated by hairlines. Pass the columns, e.g. "lg:grid-cols-2". */
export function Panes({ columns = "", children }: { columns?: string; children: ReactNode }) {
  return <div className={`grid grid-cols-1 gap-px border-y border-line bg-line not-first:border-t-0 ${columns}`}>{children}</div>;
}

export function Pane({ title, note, actions, className = "", flush = false, children }: {
  title?: string;
  note?: ReactNode;
  actions?: ReactNode;
  className?: string;
  /** No side padding: for tables that run edge to edge. */
  flush?: boolean;
  children: ReactNode;
}) {
  return (
    <section className={`min-w-0 bg-ground py-4 ${className}`}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2 px-4 md:px-6">
          <div>
            <h2 className="text-lg font-semibold">{title}</h2>
            {note && <p className="text-sm text-muted">{note}</p>}
          </div>
          {actions}
        </div>
      )}
      <div className={flush ? "" : "px-4 md:px-6"}>{children}</div>
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="max-w-prose py-2 text-muted">{children}</p>;
}

/** Shows data once it is there. After an error during a refetch the last good data stays visible. */
export function Loaded<T>({ query, children }: { query: Pick<UseQueryResult<T>, "data" | "error" | "refetch">; children: (data: T) => ReactNode }) {
  if (query.data !== undefined) return children(query.data);
  if (query.error) {
    return (
      <div role="alert" className="py-2">
        <p>{query.error.message}</p>
        <Button className="mt-3" onClick={() => void query.refetch()}>
          Try again
        </Button>
      </div>
    );
  }
  return <p className="py-2 text-muted">Loading</p>;
}

/** A row of headline figures. */
export function Figures({ items, columns }: { items: { label: string; value: ReactNode; detail?: ReactNode }[]; columns: string }) {
  return (
    <dl className={`grid gap-px border-b border-line bg-line ${columns}`}>
      {items.map((item) => (
        <div key={item.label} className="bg-ground px-4 py-3 md:px-6">
          <dt className="narrow text-sm text-muted">{item.label}</dt>
          <dd className="mt-0.5 text-xl font-semibold">{item.value}</dd>
          {item.detail && <dd className="narrow text-sm text-muted">{item.detail}</dd>}
        </div>
      ))}
    </dl>
  );
}

/** Label and value pairs in a column. */
export function Facts({ items }: { items: [label: string, value: ReactNode][] }) {
  return (
    <dl className="divide-y divide-line">
      {items.map(([label, value]) => (
        <div key={label} className="flex justify-between gap-6 py-1.5">
          <dt className="text-muted">{label}</dt>
          <dd className="text-right tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Button({ tone = "plain", className = "", ...props }: { tone?: "plain" | "primary" | "danger" } & React.ComponentProps<"button">) {
  const tones = {
    plain: "border-line-strong hover:bg-raised",
    primary: "border-amber bg-amber font-semibold text-ground hover:brightness-110",
    danger: "border-down text-down hover:bg-raised",
  };
  return (
    <button
      type="button"
      {...props}
      className={`h-8 rounded-xs border px-3 text-sm whitespace-nowrap disabled:cursor-not-allowed disabled:opacity-45 ${tones[tone]} ${className}`}
    />
  );
}

export function LoadOlder({ feed }: { feed: { hasNextPage: boolean; isFetchingNextPage: boolean; olderError: Error | null; fetchNextPage: () => unknown } }) {
  if (!feed.hasNextPage) return null;
  return (
    <div className="mt-4">
      <Button disabled={feed.isFetchingNextPage} onClick={() => void feed.fetchNextPage()}>
        {feed.isFetchingNextPage ? "Loading" : "Load older"}
      </Button>
      {feed.olderError && <p role="alert" className="mt-1 text-sm text-down">{feed.olderError.message}</p>}
    </div>
  );
}
