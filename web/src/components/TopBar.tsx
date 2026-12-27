import React from "react";
import { User, Users, RefreshCw, Search } from "lucide-react";
import type { PageId, WorkspaceMode } from "../types";

const TITLES: Record<PageId, { title: string; desc: string }> = {
  dashboard: { title: "Command Center", desc: "Unified view of your remote job hunt & client pipeline" },
  jobs: { title: "Remote Jobs", desc: "Discover, screen, and draft applications without Google Sheets" },
  startups: { title: "Startups & Founders", desc: "Show HN, YC Launches, and Funding News outreach hub" },
  clients: { title: "Client CRM", desc: "Business directory, Kanban pipeline, contacts & follow-ups" },
  social: { title: "Lead Discovery Hub", desc: "Reddit, Facebook, Google Maps (pymapscraper) & Website Contact Crawler" },
  outreach: { title: "Outreach & Review Queue", desc: "Approve job applications, client emails, WhatsApp & blacklist" },
  team: { title: "Solo & Team Mode", desc: "Switch smoothly between solo operator and multi-member team" },
  agent: { title: "AI Research Desk", desc: "Groq-powered assistant with live workspace context" },
  profiles: { title: "CV Profiles & Settings", desc: "Configure role routing, fit cutoff, daily caps & search presets" },
  system: { title: "Services & Data Import", desc: "Manage scrapers, logs, and import legacy outreach.db" },
};

export function TopBar({
  page,
  mode,
  onToggleMode,
  onRefresh,
  onOpenPalette,
  refreshing,
}: {
  page: PageId;
  mode: WorkspaceMode;
  onToggleMode: () => void;
  onRefresh: () => void;
  onOpenPalette?: () => void;
  refreshing: boolean;
}) {
  const meta = TITLES[page];
  return (
    <header className="sticky top-0 z-20 flex items-center justify-between gap-4 border-b border-zinc-800/80 bg-zinc-950/85 px-6 py-3.5 backdrop-blur-md">
      <div className="min-w-0">
        <h1 className="text-lg font-semibold text-zinc-100 tracking-tight truncate">{meta.title}</h1>
        <p className="text-xs text-zinc-400 truncate">{meta.desc}</p>
      </div>
      <div className="flex items-center gap-2.5 shrink-0">
        {onOpenPalette && (
          <button
            onClick={onOpenPalette}
            className="hidden sm:inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-900/70 px-3 py-1.5 text-xs text-zinc-400 hover:text-zinc-100 hover:border-zinc-700 cursor-pointer"
          >
            <Search className="h-3.5 w-3.5" />
            <span>Quick jump</span>
            <kbd className="rounded bg-zinc-800 px-1 py-0.5 text-[10px] text-zinc-500">⌘K</kbd>
          </button>
        )}
        <button
          onClick={onToggleMode}
          title="Toggle between Solo and Team Mode"
          className={`btn text-xs py-1.5 px-3 border ${
            mode === "team"
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300 hover:bg-emerald-500/20"
              : "bg-indigo-500/10 border-indigo-500/30 text-indigo-300 hover:bg-indigo-500/20"
          }`}
        >
          {mode === "team" ? <Users className="h-3.5 w-3.5" /> : <User className="h-3.5 w-3.5" />}
          {mode === "team" ? "Team Mode" : "Solo Mode"}
        </button>
        <button onClick={onRefresh} className="btn-secondary text-xs py-1.5 px-2.5" title="Refresh data">
          <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
        </button>
      </div>
    </header>
  );
}
