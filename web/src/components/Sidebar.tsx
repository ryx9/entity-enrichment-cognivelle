import React from "react";
import {
  LayoutDashboard,
  Briefcase,
  Rocket,
  Building2,
  Radar,
  Send,
  Users,
  Sparkles,
  FileText,
  Settings,
  User,
} from "lucide-react";
import type { PageId, WorkspaceMode } from "../types";

interface NavItem {
  id: PageId;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  group: "Core" | "Workspace";
  badge?: number;
}

export function Sidebar({
  active,
  onNavigate,
  mode,
  pendingApprovals,
  highIntentSocial,
}: {
  active: PageId;
  onNavigate: (page: PageId) => void;
  mode: WorkspaceMode;
  pendingApprovals: number;
  highIntentSocial: number;
}) {
  const items: NavItem[] = [
    { id: "dashboard", label: "Command Center", icon: LayoutDashboard, group: "Core" },
    { id: "jobs", label: "Remote Jobs", icon: Briefcase, group: "Core" },
    { id: "startups", label: "Startups & Founders", icon: Rocket, group: "Core" },
    { id: "clients", label: "Client CRM", icon: Building2, group: "Core" },
    { id: "social", label: "Reddit & FB Search", icon: Radar, group: "Core", badge: highIntentSocial || undefined },
    { id: "outreach", label: "Outreach Queue", icon: Send, group: "Core", badge: pendingApprovals || undefined },
    { id: "agent", label: "AI Research Desk", icon: Sparkles, group: "Workspace" },
    { id: "profiles", label: "CV & Settings", icon: FileText, group: "Workspace" },
    { id: "team", label: mode === "team" ? "Team & Mode" : "Solo / Team Mode", icon: mode === "team" ? Users : User, group: "Workspace" },
    { id: "system", label: "Services & Import", icon: Settings, group: "Workspace" },
  ];

  const renderGroup = (group: "Core" | "Workspace") => (
    <div key={group} className="space-y-1">
      <div className="px-3 pt-4 pb-1 text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
        {group}
      </div>
      {items
        .filter((i) => i.group === group)
        .map((item) => {
          const Icon = item.icon;
          const isActive = active === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onNavigate(item.id)}
              className={`w-full flex items-center justify-between gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-all cursor-pointer ${
                isActive
                  ? "bg-indigo-600/15 text-indigo-300 border border-indigo-500/30"
                  : "text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800/50 border border-transparent"
              }`}
            >
              <span className="flex items-center gap-2.5 truncate">
                <Icon className={`h-4 w-4 shrink-0 ${isActive ? "text-indigo-400" : "text-zinc-500"}`} />
                <span className="truncate">{item.label}</span>
              </span>
              {item.badge ? (
                <span className="rounded-full bg-indigo-500/20 text-indigo-300 px-1.5 py-0.5 text-[10px] font-semibold tabular-nums">
                  {item.badge}
                </span>
              ) : null}
            </button>
          );
        })}
    </div>
  );

  return (
    <aside className="hidden md:flex w-64 shrink-0 flex-col border-r border-zinc-800/80 bg-zinc-950/90">
      <div className="flex items-center gap-2.5 px-5 py-4 border-b border-zinc-800/80">
        <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center text-white font-bold text-sm shadow-lg shadow-indigo-500/20">
          C
        </div>
        <div className="min-w-0">
          <div className="text-sm font-semibold text-zinc-100 tracking-tight truncate">Cognivelle</div>
          <div className="text-[11px] text-zinc-500 truncate">Jobs · Clients · Outreach</div>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 pb-4">
        {renderGroup("Core")}
        {renderGroup("Workspace")}
      </nav>

      <div className="p-3 border-t border-zinc-800/80">
        <div className="rounded-lg border border-zinc-800 bg-zinc-900/60 px-3 py-2.5 flex items-center justify-between">
          <div className="flex items-center gap-2 min-w-0">
            {mode === "team" ? (
              <Users className="h-4 w-4 text-emerald-400 shrink-0" />
            ) : (
              <User className="h-4 w-4 text-indigo-400 shrink-0" />
            )}
            <div className="min-w-0">
              <div className="text-xs font-medium text-zinc-200">
                {mode === "team" ? "Team Mode" : "Solo Mode"}
              </div>
              <div className="text-[10px] text-zinc-500 truncate">
                {mode === "team" ? "Round-robin active" : "Direct operator flow"}
              </div>
            </div>
          </div>
          <button
            onClick={() => onNavigate("team")}
            className="text-[11px] text-indigo-400 hover:text-indigo-300 cursor-pointer"
          >
            Switch
          </button>
        </div>
      </div>
    </aside>
  );
}
