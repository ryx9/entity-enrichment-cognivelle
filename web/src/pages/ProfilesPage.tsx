import React, { useCallback, useEffect, useState } from "react";
import { Save, CheckCircle2, AlertTriangle, Upload, Download } from "lucide-react";
import { api } from "../api";
import type { CVProfile, WorkspaceSettings } from "../types";

const ALL_JOB_SOURCES = [
  "hn",
  "remoteok",
  "wwr",
  "remotive",
  "himalayas",
  "jobicy",
  "arbeitnow",
  "show_hn",
  "funding_news",
  "yc_launches",
  "product_hunt",
];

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
  const [subredditsText, setSubredditsText] = useState("");
  const [keywordsText, setKeywordsText] = useState("");
  const [fbQueriesText, setFbQueriesText] = useState("");

  const load = useCallback(async () => {
    try {
      const [profs, st] = await Promise.all([api.getProfiles(), api.getSettings()]);
      setProfiles(profs);
      setSettings(st);
      setSubredditsText((st.reddit_subreddits || []).join(", "));
      setKeywordsText((st.reddit_keywords || []).join(", "));
      setFbQueriesText((st.facebook_queries || []).join("\n"));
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

  const handlePdfUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      await api.uploadProfilePdf(selected, file);
      notify("success", `Uploaded ${selected}.pdf`);
      await load();
    } catch (err) {
      notify("error", (err as Error).message);
    } finally {
      e.target.value = "";
    }
  };

  const toggleSource = (src: string) => {
    if (!settings) return;
    const exists = settings.enabled_sources.includes(src);
    const next = exists
      ? settings.enabled_sources.filter((s) => s !== src)
      : [...settings.enabled_sources, src];
    setSettings({ ...settings, enabled_sources: next });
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
        enabled_sources: settings.enabled_sources,
        reddit_subreddits: subredditsText.split(",").map((s) => s.trim()).filter(Boolean),
        reddit_keywords: keywordsText.split(",").map((s) => s.trim()).filter(Boolean),
        facebook_queries: fbQueriesText.split("\n").map((s) => s.trim()).filter(Boolean),
      });
      setSettings(updated);
      onSettingsChange(updated);
      notify("success", "Settings & presets saved");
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
          <h2 className="text-sm font-semibold text-zinc-100">CV Profiles (YAML + PDF)</h2>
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
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-400 rounded-lg border border-zinc-800 bg-zinc-950/60 px-3 py-2">
            {activeProfile.pdf_exists ? (
              <span className="inline-flex items-center gap-1.5 text-emerald-400">
                <CheckCircle2 className="h-3.5 w-3.5" /> {activeProfile.role_type}.pdf ready
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-amber-400">
                <AlertTriangle className="h-3.5 w-3.5" /> No PDF uploaded yet
              </span>
            )}
            <div className="flex items-center gap-2">
              {activeProfile.pdf_exists && (
                <a href={`/api/profiles/${activeProfile.role_type}/pdf`} className="btn-ghost text-xs py-1 px-2 border border-zinc-800">
                  <Download className="h-3.5 w-3.5" /> Download
                </a>
              )}
              <label className="btn-secondary text-xs py-1 px-2.5 cursor-pointer">
                <Upload className="h-3.5 w-3.5" /> Upload PDF
                <input type="file" accept="application/pdf" className="hidden" onChange={handlePdfUpload} />
              </label>
            </div>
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

      {/* Outreach, Sources & Search Presets */}
      <form onSubmit={handleSaveSettings} className="card p-5 space-y-4 h-fit">
        <h2 className="text-sm font-semibold text-zinc-100">Outreach, Job Sources & Search Presets</h2>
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

            <div className="pt-2 border-t border-zinc-800">
              <label className="label">Enabled Job & Startup Sources</label>
              <div className="flex flex-wrap gap-1.5">
                {ALL_JOB_SOURCES.map((src) => {
                  const active = settings.enabled_sources.includes(src);
                  return (
                    <button
                      type="button"
                      key={src}
                      onClick={() => toggleSource(src)}
                      className={`rounded-md px-2.5 py-1 text-[11px] font-medium border cursor-pointer ${
                        active
                          ? "bg-indigo-600/20 border-indigo-500/40 text-indigo-300"
                          : "bg-zinc-950 border-zinc-800 text-zinc-500 hover:text-zinc-200"
                      }`}
                    >
                      {src}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <label className="label">Default Reddit Subreddits</label>
              <input className="input text-xs" value={subredditsText} onChange={(e) => setSubredditsText(e.target.value)} />
            </div>
            <div>
              <label className="label">Default Social Intent Keywords</label>
              <input className="input text-xs" value={keywordsText} onChange={(e) => setKeywordsText(e.target.value)} />
            </div>
            <div>
              <label className="label">Saved Facebook Queries (one per line)</label>
              <textarea className="input text-xs min-h-[75px]" value={fbQueriesText} onChange={(e) => setFbQueriesText(e.target.value)} />
            </div>

            <button type="submit" className="btn-primary text-xs">
              <Save className="h-3.5 w-3.5" /> Save Defaults & Presets
            </button>
          </>
        )}
      </form>
    </div>
  );
}
