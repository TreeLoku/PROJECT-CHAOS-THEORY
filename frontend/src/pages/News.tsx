import { useState } from "react";
import type { Schema } from "../api/client.ts";
import { useFeed } from "../api/hooks.ts";
import { hour, words } from "../lib/format.ts";
import { Choice, CompanyLink } from "../ui/bits.tsx";
import { Empty, Loaded, LoadOlder, Page, Pane, Panes } from "../ui/layout.tsx";

type Article = Schema<"NewsOut">;

/** Every category the newsroom assigns (backend/chaos/engine/chronicle.py). */
const CATEGORIES = [
  { value: "", label: "All" },
  { value: "economy", label: "Economy" },
  { value: "company", label: "Companies" },
  { value: "market", label: "Markets" },
  { value: "deals", label: "Deals" },
  { value: "acquisition", label: "Acquisitions" },
  { value: "bankruptcy", label: "Bankruptcies" },
];

/** An article is signed with the name of the AI provider only when that provider rewrote it (backend/chaos/agents/news.py). */
export const author = (article: Pick<Article, "author">) =>
  article.author === "anthropic" ? "Novara Newswire, rewritten by AI" : "Novara Newswire";

const LEAD_DAYS = 7;

/** The most important article of the latest seven days. The newest wins a tie. */
function leadArticle(articles: Article[]): Article | undefined {
  const newest = articles[0]?.day ?? 0;
  return articles
    .filter((a) => a.day > newest - LEAD_DAYS)
    .reduce<Article | undefined>((best, a) => (best && best.importance >= a.importance ? best : a), undefined);
}

function byDay(items: Article[]): [day: number, items: Article[]][] {
  const days = new Map<number, Article[]>();
  for (const item of items) days.set(item.day, [...(days.get(item.day) ?? []), item]);
  return [...days];
}

function Companies({ article }: { article: Article }) {
  const refs = article.events.flatMap((e) => [e.company, e.other_company]).filter((c) => c !== null);
  const companies = [...new Map(refs.map((c) => [c.id, c])).values()];
  if (companies.length === 0) return null;
  return (
    <p className="mt-1.5 flex flex-wrap gap-x-4 text-sm">
      {companies.map((c) => <CompanyLink key={c.id} company={c} />)}
    </p>
  );
}

function Sources({ article }: { article: Article }) {
  if (article.events.length === 0) return <p className="narrow mt-1 text-sm text-muted">No event record is attached.</p>;
  return (
    <ul aria-label="Based on" className="narrow mt-1 text-sm text-muted">
      {article.events.map((e) => (
        <li key={e.id}>
          Based on event {e.id}: {words(e.kind).toLowerCase()}, day {e.day} at {hour(e.hour)}
          {e.title !== article.headline && <span className="block">{e.title}</span>}
        </li>
      ))}
    </ul>
  );
}

function Lead({ article }: { article: Article }) {
  return (
    <article className="grid gap-x-12 gap-y-3 py-2 xl:grid-cols-[3fr_2fr]">
      <h2 className="wide text-2xl leading-tight font-semibold text-balance md:text-3xl">{article.headline}</h2>
      <div className="max-w-prose">
        <p className="text-sm text-muted">Day {article.day}, {author(article)}</p>
        {article.body !== article.headline && <p className="mt-1 text-lg">{article.body}</p>}
        <Companies article={article} />
        <Sources article={article} />
      </div>
    </article>
  );
}

function headlineSize(importance: number): string {
  if (importance >= 4) return "text-xl leading-snug font-semibold text-balance";
  return importance >= 2 ? "text-lg leading-snug font-semibold" : "font-semibold";
}

/** A story that is alone on its day runs across both columns, text beside the headline. */
function Story({ article, alone }: { article: Article; alone: boolean }) {
  return (
    <article className={alone ? "grid content-start gap-x-10 md:col-span-2 md:grid-cols-subgrid" : ""}>
      <h3 className={headlineSize(article.importance)}>{article.headline}</h3>
      <div className="max-w-prose">
        {article.body !== article.headline && <p className={article.importance >= 4 ? "mt-0.5" : "text-muted"}>{article.body}</p>}
        <Companies article={article} />
        <Sources article={article} />
      </div>
    </article>
  );
}

function Edition({ day, articles }: { day: number; articles: Article[] }) {
  return (
    <section className="grid gap-x-6 gap-y-3 border-b border-line px-4 py-5 last:border-0 md:grid-cols-[6.5rem_1fr] md:px-6">
      <h2 className="wide text-lg font-semibold">Day {day}</h2>
      <div className="grid max-w-6xl content-start gap-x-10 gap-y-5 md:grid-cols-2">
        {articles.toSorted((a, b) => b.importance - a.importance || b.id - a.id).map((a) => <Story key={a.id} article={a} alone={articles.length === 1} />)}
      </div>
    </section>
  );
}

function FrontPage({ articles }: { articles: Article[] }) {
  const lead = leadArticle(articles);
  return (
    <Panes>
      {lead && <Pane><Lead article={lead} /></Pane>}
      <div className="bg-ground">
        {byDay(articles.filter((a) => a !== lead)).map(([day, items]) => <Edition key={day} day={day} articles={items} />)}
      </div>
    </Panes>
  );
}

export function News() {
  const [category, setCategory] = useState("");
  const feed = useFeed<Article>("day", "/news", { category, limit: 60 });
  const label = CATEGORIES.find((c) => c.value === category)?.label.toLowerCase();
  return (
    <Page title="News" actions={<Choice label="Category" value={category} options={CATEGORIES} onChange={setCategory} />}>
      <div className="border-t border-line">
        <Loaded query={feed}>
          {() =>
            feed.items.length ? (
              <FrontPage articles={feed.items} />
            ) : (
              <div className="px-4 py-4 md:px-6">
                <Empty>{category ? `No articles about ${label} so far.` : "No news yet. Articles are written when a day closes."}</Empty>
              </div>
            )
          }
        </Loaded>
      </div>
      <div className="px-4 md:px-6"><LoadOlder feed={feed} /></div>
    </Page>
  );
}
