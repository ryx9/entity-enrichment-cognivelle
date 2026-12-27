import React, { useEffect, useMemo, useState } from "react";
import {
  Search,
  LayoutDashboard,
  Briefcase,
  Rocket,
  Building2,
  Radar,
  Send,
  Sparkles,
  FileText,
  Users,
  Settings,
  ArrowRight,
} from "lucide-react";
import type { PageId } from "../types";

interface CmdItem {
  id: string;
  label: string;
  hint: string;
  icon: React.ComponentType<{ className?: string }>;
  action: () => void;
}

export function CommandPalette({
  open,
  onClose,
  onNavigate,
  onToggleMode,
}: {
  open: boolean;
  onClose: () => void;
  onNavigate: (page: PageId) => void;
  onToggleMode: () => void;
}) {
  const [query, setQuery] = useState("");

  useEffect(() => {
    if (!open) setQuery("");
  }, [open]);

  const items: CmdItem[] = useMemo(
    () => [
      { id: "dash", label: "Command Center", hint: "Overview & BD metrics", icon: LayoutDashboard, action: () => onNavigate("dashboard") },
      { id: "jobs", label: "Remote Jobs", hint: "Poll, score & draft jobs", icon: Briefcase, action: () => onNavigate("jobs") },
      { id: "startups", label: "Startups & Founders", hint: "Show HN, YC & funding", icon: Rocket, action: () => onNavigate("startups") },
      { id: "clients", label: "Client CRM", hint: "Kanban, P1 deals & enrichment", icon: Building2, action: () => onNavigate("clients") },
      { id: "social", label: "Discovery Hub", hint: "Reddit, FB, Maps & crawler", icon: Radar, action: () => onNavigate("social") },
      { id: "outreach", label: "Outreach Queue", hint: "Approve, send SMTP & follow-ups", icon: Send, action: () => onNavigate("outreach") },
      { id: "agent", label: "AI Research Desk", hint: "Chat with Groq assistant", icon: Sparkles, action: () => onNavigate("agent") },
      { id: "profiles", label: "CV Profiles & Settings", hint: "YAML, PDF upload & presets", icon: FileText, action: () => onNavigate("profiles") },
      { id: "team", label: "Solo / Team Mode", hint: "Manage team & round-robin", icon: Users, action: () => onNavigate("team") },
      { id: "system", label: "Services & Import", hint: "Scrapers & outreach.db import", icon: Settings, action: () => onNavigate("system") },
      { id: "mode", label: "Toggle Solo / Team Mode", hint: "Quick switch workspace mode", icon: Users, action: onToggleMode },
    ],
    [onNavigate, onToggleMode],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter((it) => it.label.toLowerCase().includes(q) || it.hint.toLowerCase().includes(q));
  }, [items, query]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[14vh] px-4 bg-black/70 backdrop-blur-xs" onClick={onClose}>
      <div
        className="w-full max-w-lg rounded-2xl border border-zinc-800 bg-zinc-950 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 px-4 py-3.5 border-b border-zinc-800">
          <Search className="h-4 w-4 text-zinc-500 shrink-0" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to view or run action…"
            className="w-full bg-transparent text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
          />
          <kbd className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 text-[10px] text-zinc-500">ESC</kbd>
        </div>
        <div className="max-h-80 overflow-y-auto p-2 space-y-0.5">
          {filtered.map((it) => {
            const Icon = it.icon;
            return (
              <button
                key={it.id}
                onClick={() => {
                  it.action();
                  onClose();
                }}
                className="w-full flex items-center justify-between gap-3 rounded-lg px-3 py-2.5 text-left hover:bg-zinc-900 transition-colors cursor-pointer group"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <Icon className="h-4 w-4 text-zinc-500 group-hover:text-indigo-400 shrink-0" />
                  <div className="min-w-0">
                    <div className="text-sm text-zinc-100 font-medium truncate">{it.label}</div>
                    <div className="text-[11px] text-zinc-500 truncate">{it.hint}</div>
                  </div>
                </div>
                <ArrowRight className="h-3.5 w-3.5 text-zinc-600 opacity-0 group-hover:opacity-100 shrink-0" />
              </button>
            );
          })}
          {filtered.length === 0 && (
            <div className="py-8 text-center text-xs text-zinc-500">No matching commands.</div>
          )}
        </div>
      </div>
    </div>
  );
}
