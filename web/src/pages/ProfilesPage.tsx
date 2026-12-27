import React, { useCallback, useEffect, useState } from "react";
import { Save, CheckCircle2, AlertTriangle } from "lucide-react";
import { api } from "../api";
import type { CVProfile, WorkspaceSettings } from "../types";

export function ProfilesPage({
  notify,
  onSettingsChange,
}: {
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onSettingsChange: (s: WorkspaceSettings) => void;
}) {
  const [profiles, setProfiles] = useState<CVProfile[]>([]);
  const [selected, setSelected] = useState<"ai_ml" | "web" | "general">("ai_ml");
  const [yamlText, setYamlText] = useState("");
  const [settings, setSettings] = useState<WorkspaceSettings | null>(null);

  const load = useCallback(async () => {
    try {
      const [profs, st] = await Promise.all([api.getProfiles(), api.getSettings()]);
      setProfiles(profs);
      setSettings(st);
      const cur = profs.find((p) => p.role_type === selected);
      setYamlText(cur?.raw_yaml || "");
    } catch (e) {
      notify("error", (e as Error).message);
    }
  }, [selected, notify]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSelect = (role: "ai_ml" | "web" | "general") => {
    setSelected(role);
    const cur = profiles.find((p) => p.role_type === role);
    setYamlText(cur?.raw_yaml || "");
  };

  const handleSaveProfile = async () => {
    try {
      await api.saveProfile(selected, { raw_yaml: yamlText });
      notify("success", `Saved ${selected} CV profile`);
      await load();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    try {
      const updated = await api.patchSettings({
        workspace_name: settings.workspace_name,
        operator_name: settings.operator_name,
        operator_email: settings.operator_email,
        fit_threshold: settings.fit_threshold,
        daily_send_cap: settings.daily_send_cap,
        candidate_country: settings.candidate_country,
        target_early_career: settings.target_early_career,
      });
      setSettings(updated);
      onSettingsChange(updated);
      notify("success", "Settings saved");
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const activeProfile = profiles.find((p) => p.role_type === selected);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 max-w-6xl">
      {/* CV Profile Editor */}
      <div className="card p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-zinc-100">CV Profiles (YAML)</h2>
          <div className="flex gap-1 rounded-lg bg-zinc-950 border border-zinc-800 p-0.5">
            {(["ai_ml", "web", "general"] as const).map((r) => (
              <button
                key={r}
                onClick={() => handleSelect(r)}
                className={`rounded px-2.5 py-1 text-xs font-medium cursor-pointer ${
                  selected === r ? "bg-indigo-600 text-white" : "text-zinc-400 hover:text-zinc-100"
                }`}
              >
                {r === "ai_ml" ? "AI/ML" : r === "web" ? "Web" : "General"}
              </button>
            ))}
          </div>
        </div>

        {activeProfile && (
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            {activeProfile.pdf_exists ? (
              <span className="inline-flex items-center gap-1 text-emerald-400">
                <CheckCircle2 className="h-3.5 w-3.5" /> PDF attached ({activeProfile.role_type}.pdf)
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-amber-400">
                <AlertTriangle className="h-3.5 w-3.5" /> Place {activeProfile.role_type}.pdf in cvs/ for attachment
              </span>
            )}
          </div>
        )}

        <textarea
          className="input font-mono text-xs min-h-[340px] leading-relaxed"
          value={yamlText}
          onChange={(e) => setYamlText(e.target.value)}
        />

        <button onClick={handleSaveProfile} className="btn-primary text-xs">
          <Save className="h-3.5 w-3.5" /> Save Profile YAML
        </button>
      </div>

      {/* Outreach & Workspace Settings */}
      <form onSubmit={handleSaveSettings} className="card p-5 space-y-4 h-fit">
        <h2 className="text-sm font-semibold text-zinc-100">Outreach & Scoring Defaults</h2>
        {settings && (
          <>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="label">Workspace Name</label>
                <input className="input text-xs" value={settings.workspace_name} onChange={(e) => setSettings({ ...settings, workspace_name: e.target.value })} />
              </div>
              <div>
                <label className="label">Operator Name</label>
                <input className="input text-xs" value={settings.operator_name} onChange={(e) => setSettings({ ...settings, operator_name: e.target.value })} />
              </div>
            </div>
            <div>
              <label className="label">Operator Email</label>
              <input className="input text-xs" type="email" value={settings.operator_email} onChange={(e) => setSettings({ ...settings, operator_email: e.target.value })} />
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="label">Fit Threshold</label>
                <input className="input text-xs" type="number" min={0} max={100} value={settings.fit_threshold} onChange={(e) => setSettings({ ...settings, fit_threshold: Number(e.target.value) })} />
              </div>
              <div>
                <label className="label">Daily Send Cap</label>
                <input className="input text-xs" type="number" min={1} max={500} value={settings.daily_send_cap} onChange={(e) => setSettings({ ...settings, daily_send_cap: Number(e.target.value) })} />
              </div>
              <div>
                <label className="label">Country Code</label>
                <input className="input text-xs" maxLength={2} value={settings.candidate_country || ""} onChange={(e) => setSettings({ ...settings, candidate_country: e.target.value.toUpperCase() })} />
              </div>
            </div>
            <label className="flex items-center gap-2.5 text-xs text-zinc-300 cursor-pointer pt-1">
              <input
                type="checkbox"
                checked={settings.target_early_career}
                onChange={(e) => setSettings({ ...settings, target_early_career: e.target.checked })}
                className="rounded border-zinc-700 bg-zinc-900 text-indigo-600"
              />
              Prefer early-career roles (penalize Staff/Principal/Senior titles)
            </label>
            <button type="submit" className="btn-primary text-xs">
              <Save className="h-3.5 w-3.5" /> Save Defaults
            </button>
          </>
        )}
      </form>
    </div>
  );
}
