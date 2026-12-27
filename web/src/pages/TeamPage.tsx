import React, { useState } from "react";
import { User, Users, Plus, Trash2, CheckCircle2 } from "lucide-react";
import { api } from "../api";
import type { TeamMember, WorkspaceMode } from "../types";

export function TeamPage({
  mode,
  team,
  autoAssign,
  onModeChange,
  onTeamRefresh,
  notify,
}: {
  mode: WorkspaceMode;
  team: TeamMember[];
  autoAssign: boolean;
  onModeChange: (mode: WorkspaceMode, autoAssign?: boolean) => Promise<void>;
  onTeamRefresh: () => Promise<void>;
  notify: (kind: "success" | "error" | "info", text: string) => void;
}) {
  const [form, setForm] = useState({ name: "", contact_number: "", email: "", role: "all" });

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.addMember(form);
      setForm({ name: "", contact_number: "", email: "", role: "all" });
      await onTeamRefresh();
      notify("success", "Team member added");
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const toggleActive = async (m: TeamMember) => {
    try {
      await api.patchMember(m.id, { is_active: !m.is_active });
      await onTeamRefresh();
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const remove = async (m: TeamMember) => {
    try {
      await api.deleteMember(m.id);
      await onTeamRefresh();
      notify("info", `Removed ${m.name}`);
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      {/* Mode selector cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <button
          onClick={() => onModeChange("solo")}
          className={`card p-5 text-left transition-all cursor-pointer ${
            mode === "solo"
              ? "border-indigo-500/70 bg-indigo-500/10 ring-1 ring-indigo-500/30"
              : "hover:border-zinc-700"
          }`}
        >
          <div className="flex items-center justify-between">
            <div className="h-10 w-10 rounded-xl bg-indigo-500/15 flex items-center justify-center">
              <User className="h-5 w-5 text-indigo-400" />
            </div>
            {mode === "solo" && <CheckCircle2 className="h-5 w-5 text-indigo-400" />}
          </div>
          <h3 className="mt-4 text-base font-semibold text-zinc-100">Solo Member Mode</h3>
          <p className="mt-1 text-xs text-zinc-400 leading-relaxed">
            Streamlined single-operator workflow. Hides team assignment clutter across Remote Jobs and Client CRM so you can hunt jobs and clients at maximum speed.
          </p>
        </button>

        <button
          onClick={() => onModeChange("team")}
          className={`card p-5 text-left transition-all cursor-pointer ${
            mode === "team"
              ? "border-emerald-500/70 bg-emerald-500/10 ring-1 ring-emerald-500/30"
              : "hover:border-zinc-700"
          }`}
        >
          <div className="flex items-center justify-between">
            <div className="h-10 w-10 rounded-xl bg-emerald-500/15 flex items-center justify-center">
              <Users className="h-5 w-5 text-emerald-400" />
            </div>
            {mode === "team" && <CheckCircle2 className="h-5 w-5 text-emerald-400" />}
          </div>
          <h3 className="mt-4 text-base font-semibold text-zinc-100">Multi-Member Team Mode</h3>
          <p className="mt-1 text-xs text-zinc-400 leading-relaxed">
            Enables member CRUD, round-robin lead assignment, owner filters on both Client CRM and Remote Jobs, and live workload counts per teammate.
          </p>
        </button>
      </div>

      {/* Round-robin toggle */}
      <div className="card p-4 flex items-center justify-between gap-4">
        <div>
          <div className="text-sm font-medium text-zinc-100">Auto-assign new client leads (round-robin)</div>
          <div className="text-xs text-zinc-500">Applies when Team Mode is active and a lead is created without an owner.</div>
        </div>
        <button
          onClick={() => onModeChange(mode, !autoAssign)}
          className={`h-6 w-11 rounded-full transition-colors p-0.5 cursor-pointer ${
            autoAssign ? "bg-emerald-500" : "bg-zinc-700"
          }`}
        >
          <div className={`h-5 w-5 rounded-full bg-white transition-transform ${autoAssign ? "translate-x-5" : "translate-x-0"}`} />
        </button>
      </div>

      {/* Team Members */}
      <div className="card p-5 space-y-4">
        <h3 className="text-sm font-semibold text-zinc-100">Team Members ({team.length})</h3>
        <form onSubmit={handleAdd} className="grid grid-cols-1 sm:grid-cols-4 gap-2.5">
          <input className="input text-xs" required placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input className="input text-xs" placeholder="WhatsApp / Phone" value={form.contact_number} onChange={(e) => setForm({ ...form, contact_number: e.target.value })} />
          <input className="input text-xs" placeholder="Email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <button type="submit" className="btn-primary text-xs">
            <Plus className="h-3.5 w-3.5" /> Add Member
          </button>
        </form>

        <div className="divide-y divide-zinc-800/70">
          {team.length === 0 ? (
            <div className="py-8 text-center text-xs text-zinc-500">No team members yet. Add teammates above whenever you scale beyond solo mode.</div>
          ) : (
            team.map((m) => (
              <div key={m.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-sm font-medium text-zinc-100 flex items-center gap-2">
                    <span>{m.name}</span>
                    <span className={`badge ${m.is_active ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30" : "bg-zinc-800 text-zinc-500"}`}>
                      {m.is_active ? "Active" : "Paused"}
                    </span>
                  </div>
                  <div className="text-xs text-zinc-500 mt-0.5">
                    {m.role} · {m.email || "no email"} · {m.contact_number}
                  </div>
                </div>
                <div className="flex items-center gap-2 text-xs">
                  <span className="text-zinc-400 tabular-nums mr-1">{m.active_clients || 0} clients · {m.active_jobs || 0} jobs</span>
                  <button
                    onClick={async () => {
                      try {
                        await api.testTeamWhatsapp(m.id);
                        notify("success", `Test WhatsApp alert sent to ${m.name}`);
                      } catch (err) {
                        notify("error", (err as Error).message);
                      }
                    }}
                    className="btn-ghost text-xs py-1 px-2 border border-zinc-800"
                  >
                    Test WA
                  </button>
                  <button onClick={() => toggleActive(m)} className="btn-secondary text-xs py-1 px-2.5">
                    {m.is_active ? "Pause" : "Activate"}
                  </button>
                  <button onClick={() => remove(m)} className="btn-ghost p-1.5 text-rose-400">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
