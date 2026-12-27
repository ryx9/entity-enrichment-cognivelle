import React, { useCallback, useEffect, useState } from "react";
import {
  Search,
  RefreshCw,
  Plus,
  Sparkles,
  ExternalLink,
  Mail,
  Send,
  Filter,
  Download,
  Trash2,
  Layers,
} from "lucide-react";
import { api } from "../api";
import type { JobLead, TeamMember, WorkspaceMode } from "../types";
import { CvBadge, ScorePill, StatusBadge } from "../components/Badges";
import { Drawer } from "../components/Drawer";
import { Modal } from "../components/Modal";

export function JobsHub({
  mode,
  team,
  notify,
  onStatsChange,
}: {
  mode: WorkspaceMode;
  team: TeamMember[];
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onStatsChange: () => void;
}) {
  const [items, setItems] = useState<JobLead[]>([]);
  const [total, setTotal] = useState(0);
  const [sources, setSources] = useState<{ source: string; cnt: number }[]>([]);
  const [loading, setLoading] = useState(false);
  const [polling, setPolling] = useState(false);
  const [screening, setScreening] = useState(false);

  const [tab, setTab] = useState<"relevant" | "all" | "qualified" | "no_email" | "manual">("relevant");
  const [search, setSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [cvFilter, setCvFilter] = useState("");
  const [channelFilter, setChannelFilter] = useState("");
  const [ownerFilter, setOwnerFilter] = useState("");

  const [selected, setSelected] = useState<JobLead | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [newJob, setNewJob] = useState({
    company: "",
    role: "",
    contact_email: "",
    source_link: "",
    location: "Remote",
    notes: "",
    owner_member_id: "",
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getJobs({
        search,
        source: tab === "manual" ? "manual" : sourceFilter,
        cv: cvFilter,
        apply_channel: channelFilter,
        min_fit: tab === "relevant" ? 72 : undefined,
        status: tab === "qualified" ? "Qualified" : tab === "no_email" ? "No contact email" : "",
        owner_member_id: ownerFilter ? Number(ownerFilter) : undefined,
        limit: 120,
      });
      setItems(res.items);
      setTotal(res.total);
      setSources(res.facets.sources);
    } catch (e) {
      notify("error", (e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [search, sourceFilter, cvFilter, channelFilter, ownerFilter, tab, notify]);

  useEffect(() => {
    load();
  }, [load]);

  const handlePoll = async () => {
    setPolling(true);
    try {
      const res = await api.pollJobs(["hn", "remoteok", "wwr", "remotive", "himalayas", "jobicy", "arbeitnow"]);
      const added = Object.values(res.results).reduce((acc, v) => acc + (Number(v.new) || 0), 0);
      notify("success", `Polled job boards — ${added} new listings imported`);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    } finally {
      setPolling(false);
    }
  };

  const handleScreen = async () => {
    setScreening(true);
    try {
      const res = await api.screenJobs(60);
      notify("success", `Screened ${res.screened} jobs (${res.breakdown.Qualified || 0} qualified)`);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    } finally {
      setScreening(false);
    }
  };

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createJob({
        ...newJob,
        owner_member_id: newJob.owner_member_id ? Number(newJob.owner_member_id) : null,
      });
      notify("success", "Job lead added & scored");
      setAddOpen(false);
      setNewJob({ company: "", role: "", contact_email: "", source_link: "", location: "Remote", notes: "", owner_member_id: "" });
      await load();
      onStatsChange();
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const openDetail = async (job: JobLead) => {
    setSelected(job);
    try {
      const full = await api.getJob(job.id);
      setSelected(full);
    } catch {
      /* keep preview */
    }
  };

  const handleDraft = async (job: JobLead) => {
    try {
      const res = await api.draftJob(job.id);
      notify("success", `Draft queued for ${job.company} (${res.engine || "template"}) — check Outreach Queue`);
      await load();
      onStatsChange();
      setSelected(null);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleBatchDraft = async () => {
    try {
      const res = await api.batchDraftJobs(10, false);
      notify("success", `Queued ${res.drafted} drafts for top qualified jobs`);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteJob(id);
      notify("info", "Job lead deleted");
      setSelected(null);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleUpdateField = async (id: string, patch: Record<string, unknown>) => {
    try {
      const updated = await api.patchJob(id, patch);
      setSelected(updated);
      setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...updated } : it)));
      notify("success", "Updated");
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  return (
    <div className="space-y-4">
      {/* Top actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1 rounded-lg bg-zinc-900 border border-zinc-800 p-1">
          {[
            { id: "relevant", label: "High Quality (72+)" },
            { id: "qualified", label: "Has Email" },
            { id: "no_email", label: "Apply on Source" },
            { id: "manual", label: "Manual" },
            { id: "all", label: "All Raw" },
          ].map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id as typeof tab)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                tab === t.id ? "bg-indigo-600 text-white" : "text-zinc-400 hover:text-zinc-100"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={handlePoll} disabled={polling} className="btn-secondary text-xs">
            <RefreshCw className={`h-3.5 w-3.5 ${polling ? "animate-spin" : ""}`} />
            {polling ? "Polling…" : "Poll Boards"}
          </button>
          <button onClick={handleScreen} disabled={screening} className="btn-secondary text-xs">
            <Sparkles className={`h-3.5 w-3.5 text-amber-400 ${screening ? "animate-pulse" : ""}`} />
            {screening ? "Scoring…" : "Score Pending"}
          </button>
          <button onClick={handleBatchDraft} className="btn-secondary text-xs">
            <Layers className="h-3.5 w-3.5 text-sky-400" /> Draft Top 10
          </button>
          <a href="/api/export/jobs" className="btn-secondary text-xs">
            <Download className="h-3.5 w-3.5" /> CSV
          </a>
          <button onClick={() => setAddOpen(true)} className="btn-primary text-xs">
            <Plus className="h-3.5 w-3.5" /> Add Lead
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="card p-3 flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="h-4 w-4 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            className="input pl-9 py-1.5 text-xs"
            placeholder="Search company, role, domain, location…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select className="input w-auto text-xs py-1.5" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
          <option value="">All sources</option>
          {sources.map((s) => (
            <option key={s.source} value={s.source}>
              {s.source} ({s.cnt})
            </option>
          ))}
        </select>
        <select className="input w-auto text-xs py-1.5" value={cvFilter} onChange={(e) => setCvFilter(e.target.value)}>
          <option value="">All CVs</option>
          <option value="ai_ml">AI/ML</option>
          <option value="web">Web</option>
          <option value="general">General</option>
        </select>
        <select className="input w-auto text-xs py-1.5" value={channelFilter} onChange={(e) => setChannelFilter(e.target.value)}>
          <option value="">All Channels</option>
          <option value="personal">Personal Apply</option>
          <option value="cognivelle">Cognivelle Pitch</option>
        </select>
        {mode === "team" && (
          <select className="input w-auto text-xs py-1.5" value={ownerFilter} onChange={(e) => setOwnerFilter(e.target.value)}>
            <option value="">All team</option>
            {team.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        )}
        <div className="flex items-center gap-1.5 text-xs text-zinc-500 px-2">
          <Filter className="h-3.5 w-3.5" />
          <span className="tabular-nums">{total} total</span>
        </div>
      </div>

      {/* Table */}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-zinc-800 bg-zinc-900/80 text-left text-[11px] uppercase tracking-wider text-zinc-400">
                <th className="px-4 py-3 font-medium">Role & Company</th>
                <th className="px-4 py-3 font-medium">Source</th>
                <th className="px-4 py-3 font-medium">Apply As</th>
                <th className="px-4 py-3 font-medium">Fit</th>
                <th className="px-4 py-3 font-medium">CV</th>
                <th className="px-4 py-3 font-medium">Status</th>
                {mode === "team" && <th className="px-4 py-3 font-medium">Owner</th>}
                <th className="px-4 py-3 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/60">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-xs text-zinc-500">Loading jobs…</td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-xs text-zinc-500">
                    No matching job leads. Click <strong className="text-zinc-300">Poll Boards</strong> or <strong className="text-zinc-300">Add Lead</strong>.
                  </td>
                </tr>
              ) : (
                items.map((j) => (
                  <tr
                    key={j.id}
                    onClick={() => openDetail(j)}
                    className="hover:bg-zinc-800/40 transition-colors cursor-pointer"
                  >
                    <td className="px-4 py-3 max-w-xs">
                      <div className="font-medium text-zinc-100 truncate">{j.role || "General Role"}</div>
                      <div className="text-xs text-zinc-400 truncate flex items-center gap-1.5">
                        <span>{j.company}</span>
                        {j.location && <span className="text-zinc-600">· {j.location}</span>}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-xs text-zinc-400">{j.source}</td>
                    <td className="px-4 py-3">
                      {j.apply_channel === "cognivelle" ? (
                        <span className="badge bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                          Cognivelle{j.engagement_type ? ` · ${j.engagement_type.replace("_", " ")}` : ""}
                        </span>
                      ) : j.apply_channel === "personal" ? (
                        <span className="badge bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                          Personal{j.engagement_type ? ` · ${j.engagement_type.replace("_", " ")}` : ""}
                        </span>
                      ) : (
                        <span className="text-[11px] text-zinc-600">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3"><ScorePill score={j.fit} /></td>
                    <td className="px-4 py-3"><CvBadge cv={j.cv} /></td>
                    <td className="px-4 py-3"><StatusBadge status={j.status} /></td>
                    {mode === "team" && (
                      <td className="px-4 py-3 text-xs text-zinc-400">{j.owner_name || "Unassigned"}</td>
                    )}
                    <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center gap-1.5">
                        {j.source_link && (
                          <a
                            href={j.source_link}
                            target="_blank"
                            rel="noreferrer"
                            className="btn-ghost p-1.5"
                            title="Open listing"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        )}
                        <button
                          onClick={() => handleDraft(j)}
                          className="btn-secondary py-1 px-2.5 text-xs"
                          title="Draft email"
                        >
                          <Send className="h-3 w-3" /> Draft
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Detail Drawer */}
      <Drawer
        open={Boolean(selected)}
        title={selected?.role || selected?.company || "Job Detail"}
        subtitle={selected ? `${selected.company} · ${selected.source}` : ""}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={selected.status} />
              <ScorePill score={selected.fit} />
              <CvBadge cv={selected.cv} />
              {selected.source_link && (
                <a href={selected.source_link} target="_blank" rel="noreferrer" className="btn-ghost text-xs py-1 px-2 border border-zinc-800">
                  <ExternalLink className="h-3.5 w-3.5" /> Open Posting
                </a>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="label">Contact Email</label>
                <div className="flex gap-2">
                  <input
                    className="input text-xs"
                    defaultValue={selected.contact_email || ""}
                    onBlur={(e) => {
                      if (e.target.value !== (selected.contact_email || "")) {
                        handleUpdateField(selected.id, { contact_email: e.target.value });
                      }
                    }}
                    placeholder="hiring@company.com"
                  />
                </div>
              </div>
              <div>
                <label className="label">Status</label>
                <select
                  className="input text-xs"
                  value={selected.status}
                  onChange={(e) => handleUpdateField(selected.id, { status: e.target.value })}
                >
                  {["New", "Qualified", "No contact email", "Draft queued", "Sent", "Replied", "Skipped", "Rejected"].map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label">Apply Channel (Personal vs Cognivelle)</label>
                <div className="flex gap-2">
                  <select
                    className="input text-xs flex-1"
                    value={selected.apply_channel || "personal"}
                    onChange={(e) => handleUpdateField(selected.id, { apply_channel: e.target.value })}
                  >
                    <option value="personal">Personal (Apply w/ CV)</option>
                    <option value="cognivelle">Cognivelle (Pitch Studio)</option>
                  </select>
                  <button
                    onClick={async () => {
                      try {
                        const updated = await api.classifyJob(selected.id, true);
                        setSelected(updated);
                        setItems((prev) => prev.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)));
                        notify("success", `Classified as ${updated.apply_channel} (${updated.classified_by})`);
                      } catch (err) {
                        notify("error", (err as Error).message);
                      }
                    }}
                    className="btn-secondary text-xs shrink-0"
                    title="Re-classify with Groq"
                  >
                    <Sparkles className="h-3.5 w-3.5 text-purple-400" />
                  </button>
                </div>
              </div>
              {selected.channel_reason && (
                <div className="sm:col-span-2 text-xs text-zinc-400 rounded-lg border border-zinc-800 bg-zinc-900/40 px-3 py-2">
                  <span className="text-purple-300 font-medium">Channel rationale ({selected.classified_by || "heuristic"}): </span>
                  {selected.channel_reason}
                </div>
              )}
              {mode === "team" && (
                <div>
                  <label className="label">Assigned Member</label>
                  <select
                    className="input text-xs"
                    value={selected.owner_member_id || ""}
                    onChange={(e) => handleUpdateField(selected.id, { owner_member_id: e.target.value ? Number(e.target.value) : null })}
                  >
                    <option value="">Unassigned</option>
                    {team.map((m) => (
                      <option key={m.id} value={m.id}>{m.name}</option>
                    ))}
                  </select>
                </div>
              )}
            </div>

            {(selected.score_reason || selected.cv_reason) && (
              <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 space-y-2 text-xs">
                {selected.score_reason && (
                  <div>
                    <span className="text-zinc-500">Score reason: </span>
                    <span className="text-zinc-200">{selected.score_reason}</span>
                  </div>
                )}
                {selected.cv_reason && (
                  <div>
                    <span className="text-zinc-500">CV routing: </span>
                    <span className="text-zinc-200">{selected.cv_reason}</span>
                  </div>
                )}
              </div>
            )}

            <div>
              <label className="label">Listing Description / Notes</label>
              <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-4 text-xs text-zinc-300 whitespace-pre-wrap leading-relaxed max-h-64 overflow-y-auto">
                {selected.description || selected.notes || "No description stored."}
              </div>
            </div>

            <div className="flex items-center gap-2 pt-2 border-t border-zinc-800">
              <button onClick={() => handleDraft(selected)} className="btn-primary text-xs">
                <Mail className="h-3.5 w-3.5" /> Generate Email Draft
              </button>
              <button
                onClick={() => handleUpdateField(selected.id, { status: "Skipped" })}
                className="btn-ghost text-xs"
              >
                Skip Lead
              </button>
              <button
                onClick={() => handleDelete(selected.id)}
                className="btn-danger text-xs ml-auto"
              >
                <Trash2 className="h-3.5 w-3.5" /> Delete
              </button>
            </div>
          </div>
        )}
      </Drawer>

      {/* Add Manual Job Modal */}
      <Modal open={addOpen} title="Add Job or Founder Lead" onClose={() => setAddOpen(false)}>
        <form onSubmit={handleAdd} className="space-y-3.5">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">Company *</label>
              <input className="input" required value={newJob.company} onChange={(e) => setNewJob({ ...newJob, company: e.target.value })} />
            </div>
            <div>
              <label className="label">Role / Hint</label>
              <input className="input" placeholder="e.g. AI Engineer" value={newJob.role} onChange={(e) => setNewJob({ ...newJob, role: e.target.value })} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">Contact Email</label>
              <input className="input" type="email" value={newJob.contact_email} onChange={(e) => setNewJob({ ...newJob, contact_email: e.target.value })} />
            </div>
            <div>
              <label className="label">Location</label>
              <input className="input" value={newJob.location} onChange={(e) => setNewJob({ ...newJob, location: e.target.value })} />
            </div>
          </div>
          <div>
            <label className="label">Source / Listing URL</label>
            <input className="input" placeholder="https://…" value={newJob.source_link} onChange={(e) => setNewJob({ ...newJob, source_link: e.target.value })} />
          </div>
          {mode === "team" && team.length > 0 && (
            <div>
              <label className="label">Assign To</label>
              <select className="input" value={newJob.owner_member_id} onChange={(e) => setNewJob({ ...newJob, owner_member_id: e.target.value })}>
                <option value="">Unassigned</option>
                {team.map((m) => (
                  <option key={m.id} value={m.id}>{m.name}</option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label className="label">Notes / Job Description</label>
            <textarea className="input min-h-[90px]" value={newJob.notes} onChange={(e) => setNewJob({ ...newJob, notes: e.target.value })} />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setAddOpen(false)} className="btn-ghost text-xs">Cancel</button>
            <button type="submit" className="btn-primary text-xs">Add & Auto-Score</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
