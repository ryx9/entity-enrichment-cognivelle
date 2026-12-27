import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, ExternalLink, Send, Search, Rocket, Download } from "lucide-react";
import { api } from "../api";
import type { StartupLead } from "../types";
import { StatusBadge } from "../components/Badges";

const BUCKETS = [
  { id: "", label: "All Discoveries" },
  { id: "founder_outreach", label: "Founder Outreach" },
  { id: "new_startup", label: "New Startups" },
  { id: "personal_project", label: "Personal Projects" },
  { id: "unclear", label: "Unclear Launches" },
];

export function StartupsHub({
  notify,
  onStatsChange,
}: {
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onStatsChange: () => void;
}) {
  const [bucket, setBucket] = useState("founder_outreach");
  const [search, setSearch] = useState("");
  const [items, setItems] = useState<StartupLead[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [polling, setPolling] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api.getStartups(bucket, search);
      setItems(res.items);
      setCounts(res.counts);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  }, [bucket, search, notify]);

  useEffect(() => {
    load();
  }, [load]);

  const handlePoll = async () => {
    setPolling(true);
    try {
      const res = await api.pollJobs(["show_hn", "yc_launches", "funding_news"]);
      const added = Object.values(res.results).reduce((acc, v) => acc + (Number(v.new) || 0), 0);
      notify("success", `Polled startup feeds — ${added} new discoveries`);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    } finally {
      setPolling(false);
    }
  };

  const handlePromote = async (s: StartupLead) => {
    try {
      await api.patchStartup(s.id, { bucket: "founder_outreach", status: "Shortlisted" });
      notify("success", `${s.company} moved to Founder Outreach`);
      await load();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleDraft = async (s: StartupLead) => {
    try {
      await api.draftJob(s.id);
      notify("success", `Founder outreach draft queued for ${s.company}`);
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 rounded-lg bg-zinc-900 border border-zinc-800 p-1">
          {BUCKETS.map((b) => {
            const cnt = b.id ? counts[b.id] || 0 : Object.values(counts).reduce((a, c) => a + c, 0);
            return (
              <button
                key={b.id}
                onClick={() => setBucket(b.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                  bucket === b.id ? "bg-indigo-600 text-white" : "text-zinc-400 hover:text-zinc-100"
                }`}
              >
                {b.label} <span className="opacity-70 ml-1 tabular-nums">{cnt}</span>
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-2">
          <a href="/api/export/startups" className="btn-secondary text-xs">
            <Download className="h-3.5 w-3.5" /> CSV
          </a>
          <button onClick={handlePoll} disabled={polling} className="btn-primary text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${polling ? "animate-spin" : ""}`} />
            {polling ? "Refreshing…" : "Poll Startups"}
          </button>
        </div>
      </div>

      <div className="relative max-w-md">
        <Search className="h-4 w-4 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
        <input
          className="input pl-9 py-1.5 text-xs"
          placeholder="Filter startups by name, domain, or launch title…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {items.length === 0 ? (
        <div className="card p-12 text-center text-sm text-zinc-500">
          <Rocket className="h-8 w-8 mx-auto mb-3 text-zinc-700" />
          No startup launches yet. Click <strong className="text-zinc-300">Poll Startups</strong> to pull Show HN, YC & Funding News.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {items.map((s) => (
            <div key={s.id} className="card p-4 flex flex-col justify-between gap-3 hover:border-zinc-700 transition-colors">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="text-sm font-semibold text-zinc-100 truncate">{s.company}</h3>
                    <div className="text-[11px] text-zinc-500 mt-0.5">{s.source} · {s.domain || "no domain"}</div>
                  </div>
                  <StatusBadge status={s.bucket} />
                </div>
                {s.role && <p className="mt-2 text-xs text-zinc-300 line-clamp-2">{s.role}</p>}
                <div className="mt-3 flex gap-2">
                  <select
                    className="input py-1 text-[11px] w-auto"
                    value={s.triage_status || "New"}
                    onChange={async (e) => {
                      await api.patchStartup(s.id, { status: e.target.value });
                      setItems((prev) => prev.map((it) => (it.id === s.id ? { ...it, triage_status: e.target.value } : it)));
                    }}
                  >
                    {["New", "Shortlisted", "Contacted", "Ignored"].map((st) => (
                      <option key={st} value={st}>{st}</option>
                    ))}
                  </select>
                  <input
                    className="input py-1 text-[11px] flex-1"
                    placeholder="Notes…"
                    defaultValue={s.triage_notes || ""}
                    onBlur={async (e) => {
                      if (e.target.value !== (s.triage_notes || "")) {
                        await api.patchStartup(s.id, { notes: e.target.value });
                        notify("info", "Startup note saved");
                      }
                    }}
                  />
                </div>
              </div>
              <div className="flex items-center justify-between gap-2 pt-3 border-t border-zinc-800/80">
                <div className="flex items-center gap-1.5">
                  {s.source_link && (
                    <a href={s.source_link} target="_blank" rel="noreferrer" className="btn-ghost p-1.5 text-xs" title="Open launch post">
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                  {s.bucket !== "founder_outreach" && (
                    <button onClick={() => handlePromote(s)} className="btn-ghost text-xs py-1 px-2 text-indigo-400">
                      Promote
                    </button>
                  )}
                </div>
                <button onClick={() => handleDraft(s)} className="btn-secondary text-xs py-1 px-2.5">
                  <Send className="h-3 w-3" /> Draft Pitch
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
