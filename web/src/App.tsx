import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { OverviewData, PageId, TeamMember, WorkspaceMode, WorkspaceSettings } from "./types";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { ToastContainer, type ToastMessage } from "./components/Toast";
import { Dashboard } from "./pages/Dashboard";
import { JobsHub } from "./pages/JobsHub";
import { StartupsHub } from "./pages/StartupsHub";
import { ClientCRM } from "./pages/ClientCRM";
import { SocialSearch } from "./pages/SocialSearch";
import { OutreachQueue } from "./pages/OutreachQueue";
import { TeamPage } from "./pages/TeamPage";
import { AgentDesk } from "./pages/AgentDesk";
import { ProfilesPage } from "./pages/ProfilesPage";
import { SystemPage } from "./pages/SystemPage";

export function App() {
  const [page, setPage] = useState<PageId>("dashboard");
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [settings, setSettings] = useState<WorkspaceSettings | null>(null);
  const [team, setTeam] = useState<TeamMember[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const notify = useCallback((kind: "success" | "error" | "info", text: string) => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev.slice(-3), { id, kind, text }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    try {
      const [ov, st, tm] = await Promise.all([api.overview(), api.getSettings(), api.getTeam()]);
      setOverview(ov);
      setSettings(st);
      setTeam(tm);
    } catch (e) {
      notify("error", `Failed to load workspace: ${(e as Error).message}`);
    } finally {
      setRefreshing(false);
    }
  }, [notify]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const mode: WorkspaceMode = settings?.workspace_mode || overview?.workspace_mode || "solo";

  const handleModeChange = async (newMode: WorkspaceMode, autoAssign?: boolean) => {
    const patch: Partial<WorkspaceSettings> = { workspace_mode: newMode };
    if (autoAssign !== undefined) patch.auto_assign_team = autoAssign;
    const updated = await api.patchSettings(patch);
    setSettings(updated);
    setOverview((prev) => (prev ? { ...prev, workspace_mode: newMode } : prev));
    notify("success", `Switched to ${newMode === "team" ? "Team" : "Solo"} Mode`);
  };

  return (
    <div className="flex h-full bg-zinc-950 text-zinc-100">
      <Sidebar
        active={page}
        onNavigate={setPage}
        mode={mode}
        pendingApprovals={overview?.kpis.pending_approvals || 0}
        highIntentSocial={overview?.kpis.social_high_intent || 0}
      />
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <TopBar
          page={page}
          mode={mode}
          onToggleMode={() => handleModeChange(mode === "solo" ? "team" : "solo")}
          onRefresh={refreshAll}
          refreshing={refreshing}
        />
        <main className="flex-1 overflow-y-auto p-6">
          {page === "dashboard" && <Dashboard data={overview} onNavigate={setPage} onRefresh={refreshAll} notify={notify} />}
          {page === "jobs" && (
            <JobsHub mode={mode} team={team} notify={notify} onStatsChange={refreshAll} />
          )}
          {page === "startups" && <StartupsHub notify={notify} onStatsChange={refreshAll} />}
          {page === "clients" && (
            <ClientCRM mode={mode} team={team} notify={notify} onStatsChange={refreshAll} />
          )}
          {page === "social" && <SocialSearch notify={notify} onStatsChange={refreshAll} />}
          {page === "outreach" && <OutreachQueue notify={notify} onStatsChange={refreshAll} />}
          {page === "team" && (
            <TeamPage
              mode={mode}
              team={team}
              autoAssign={settings?.auto_assign_team ?? true}
              onModeChange={handleModeChange}
              onTeamRefresh={async () => setTeam(await api.getTeam())}
              notify={notify}
            />
          )}
          {page === "agent" && <AgentDesk />}
          {page === "profiles" && (
            <ProfilesPage notify={notify} onSettingsChange={(s) => setSettings(s)} />
          )}
          {page === "system" && <SystemPage notify={notify} onStatsChange={refreshAll} />}
        </main>
      </div>
      <ToastContainer toasts={toasts} onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))} />
    </div>
  );
}
export default App;
