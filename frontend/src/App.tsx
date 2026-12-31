import { useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Bell, Clapperboard, Flame, Library, Menu, Moon, Palette, Pause, Play, Send, Settings as SettingsIcon, Sun, X } from "lucide-react";
import { api, type Summary } from "./api";
import { MemoryPanel } from "./components/MemoryPanel";
import { useApi } from "./hooks";
import Today from "./pages/Today";
import Review from "./pages/Review";
import LibraryPage from "./pages/Library";
import Sources from "./pages/Sources";
import Discover from "./pages/Discover";
import Schedule from "./pages/Schedule";
import Pages from "./pages/Pages";
import Analytics from "./pages/Analytics";
import Optimizer from "./pages/Optimizer";
import Comments from "./pages/Comments";
import Jobs from "./pages/Jobs";
import Settings from "./pages/Settings";
import Faceless from "./pages/Faceless";
import FacelessProject from "./pages/FacelessProject";
import ClipDetail from "./pages/ClipDetail";
import VideoDetail from "./pages/VideoDetail";
import LooksPage from "./pages/LooksPage";

type Badge = "review" | "replies_waiting";
type Section = { to: string; label: string; icon: typeof Flame; badge?: Badge; also?: string[]; tabs?: { to: string; label: string; badge?: Badge }[] };

/** The five places you work in, plus Settings. Everything else is a tab inside one of them. */
const SECTIONS: Section[] = [
  { to: "/", label: "Home", icon: Flame },
  { to: "/review", label: "Review", icon: Clapperboard, badge: "review", also: ["/clips"] },
  { to: "/library", label: "Videos", icon: Library, also: ["/videos"], tabs: [
    { to: "/library", label: "Your videos" }, { to: "/faceless", label: "Faceless studio" }, { to: "/discover", label: "Viral finder" }] },
  { to: "/looks", label: "Looks", icon: Palette },
  { to: "/schedule", label: "Publish", icon: Send, badge: "replies_waiting", tabs: [
    { to: "/schedule", label: "Schedule" }, { to: "/pages", label: "Pages" }, { to: "/comments", label: "Comments", badge: "replies_waiting" },
    { to: "/analytics", label: "Analytics" }, { to: "/optimizer", label: "Optimizer" }] },
];
const SETTINGS: Section = { to: "/settings", label: "Settings", icon: SettingsIcon, tabs: [
  { to: "/settings", label: "Settings" }, { to: "/sources", label: "Sources & rights" }, { to: "/jobs", label: "Activity" }] };
const inside = (path: string, root: string) => path === root || (root !== "/" && path.startsWith(root + "/"));
const covers = (s: Section, path: string) => [s.to, ...(s.also || []), ...(s.tabs || []).map((t) => t.to)].some((r) => inside(path, r));

export default function App() {
  const { data: summary, reload } = useApi<Summary>("/summary", 8000);
  const [open, setOpen] = useState(false);
  const [theme, setTheme] = useState<string>(() => document.documentElement.dataset.theme || "dark");
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);

  const section = [...SECTIONS, SETTINGS].find((x) => covers(x, loc.pathname));

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("cf-theme", next); } catch { /* ignore */ }
  }

  async function togglePause() {
    await api.post("/automation", { paused: !summary?.paused });
    reload();
  }

  return (
    <div className="flex h-full">
      <aside className={`fixed inset-y-0 left-0 z-40 flex w-60 shrink-0 flex-col border-r border-line bg-surface transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex h-14 items-center gap-2 px-5">
          <img src="/icon.svg" className="h-7 w-7" alt="" />
          <span className="font-semibold tracking-tight">AutoShorts</span>
          <button className="btn-ghost ml-auto !p-1.5 md:hidden" onClick={() => setOpen(false)} aria-label="Close menu"><X size={16} /></button>
        </div>
        <nav className="min-h-0 flex-1 overflow-y-auto px-3 py-1">
          <div className="space-y-0.5 pt-1">{SECTIONS.map((x) => <SectionLink key={x.to} s={x} path={loc.pathname} summary={summary} />)}</div>
        </nav>
        <div className="space-y-2 border-t border-line p-3">
          <MemoryPanel />
          <SectionLink s={SETTINGS} path={loc.pathname} summary={summary} />
          <div className="flex gap-1">
            <button onClick={togglePause} title={summary?.paused ? "Nothing is processed or posted until you resume" : "Pause all processing and posting"}
              className={`btn flex-1 !justify-start !px-3 !py-1.5 ${summary?.paused ? "bg-warn/15 text-warn" : "text-dim hover:bg-hover hover:text-ink"}`}>
              {summary?.paused ? <Play size={16} /> : <Pause size={16} />} {summary?.paused ? "Paused: resume" : "Pause"}
            </button>
            <button onClick={toggleTheme} className="btn-ghost !p-2" aria-label={theme === "dark" ? "Light mode" : "Dark mode"} title={theme === "dark" ? "Light mode" : "Dark mode"}>
              {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}</button>
          </div>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/50 md:hidden" onClick={() => setOpen(false)} />}

      <main className="min-w-0 flex-1 overflow-y-auto">
        <div className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-page/80 px-4 backdrop-blur md:hidden">
          <button className="btn-ghost !p-1.5" onClick={() => setOpen(true)} aria-label="Open menu"><Menu size={18} /></button>
          <span className="font-semibold">AutoShorts</span>
          <NavLink to="/" className="ml-auto text-dim"><Bell size={18} /></NavLink>
        </div>
        {section?.tabs && (
          <nav aria-label={section.label} className="flex gap-1 overflow-x-auto border-b border-line px-4 md:px-8">
            {section.tabs.map((t) => {
              const on = inside(loc.pathname, t.to) || (t.to === section.to && !section.tabs!.some((x) => inside(loc.pathname, x.to)));
              const n = t.badge && summary ? summary[t.badge] : 0;
              return <NavLink key={t.to} to={t.to} className={`-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-3 text-sm ${on ? "border-brand text-ink" : "border-transparent text-dim hover:text-ink"}`}>
                {t.label}{n ? <span className="rounded-full bg-brand px-1.5 text-[11px] font-semibold text-brand-ink">{n}</span> : null}</NavLink>;
            })}
          </nav>
        )}
        <Routes>
          <Route path="/" element={<Today summary={summary} />} />
          <Route path="/review" element={<Review />} />
          <Route path="/clips/:id" element={<ClipDetail />} />
          <Route path="/library" element={<LibraryPage />} />
          <Route path="/videos/:id" element={<VideoDetail />} />
          <Route path="/sources" element={<Sources />} />
          <Route path="/discover" element={<Discover />} />
          <Route path="/schedule" element={<Schedule />} />
          <Route path="/pages" element={<Pages />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/optimizer" element={<Optimizer />} />
          <Route path="/comments" element={<Comments />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/looks" element={<LooksPage />} />
          <Route path="/faceless" element={<Faceless />} />
          <Route path="/faceless/:id" element={<FacelessProject />} />
          <Route path="*" element={<Today summary={summary} />} />
        </Routes>
      </main>
    </div>
  );
}

function SectionLink({ s, path, summary }: { s: Section; path: string; summary: Summary | null }) {
  const count = s.badge && summary ? summary[s.badge] : 0;
  const on = covers(s, path);
  return (
    <NavLink to={s.to} aria-current={on ? "page" : undefined} className={`flex items-center gap-3 rounded-xl px-3 py-2 text-sm ${on ? "bg-hover font-medium text-ink" : "text-dim hover:bg-hover hover:text-ink"}`}>
      <s.icon size={17} className={on ? "text-brand" : ""} /><span>{s.label}</span>
      {count ? <span className="ml-auto rounded-full bg-brand px-1.5 text-[11px] font-semibold text-brand-ink">{count}</span> : null}
    </NavLink>
  );
}
