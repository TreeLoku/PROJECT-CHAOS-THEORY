import { lazy } from "react";
import { Route, Routes } from "react-router";
import { AgentActivity } from "./pages/AgentActivity.tsx";
import { Ceo } from "./pages/Ceo.tsx";
import { Ceos } from "./pages/Ceos.tsx";
import { Companies } from "./pages/Companies.tsx";
import { Company } from "./pages/Company.tsx";
import { Economy } from "./pages/Economy.tsx";
import { Leaderboard } from "./pages/Leaderboard.tsx";
import { Marketplace } from "./pages/Marketplace.tsx";
import { News } from "./pages/News.tsx";
import { Overview } from "./pages/Overview.tsx";
import { Settings } from "./pages/Settings.tsx";
import { Timeline } from "./pages/Timeline.tsx";
import { TextLink } from "./ui/bits.tsx";
import { Page } from "./ui/layout.tsx";
import { Lazy } from "./ui/lazy.tsx";
import { Shell } from "./ui/shell.tsx";

const World = lazy(() => import("./world/index.tsx"));

function NotFound() {
  return <Page title="Page not found" note={<TextLink to="/">Back to the overview</TextLink>}>{null}</Page>;
}

export function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Overview />} />
        <Route path="world" element={<Lazy><World /></Lazy>} />
        <Route path="companies" element={<Companies />} />
        <Route path="companies/:id" element={<Company />} />
        <Route path="ceos" element={<Ceos />} />
        <Route path="ceos/:id" element={<Ceo />} />
        <Route path="economy" element={<Economy />} />
        <Route path="marketplace" element={<Marketplace />} />
        <Route path="news" element={<News />} />
        <Route path="leaderboard" element={<Leaderboard />} />
        <Route path="timeline" element={<Timeline />} />
        <Route path="agents" element={<AgentActivity />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
