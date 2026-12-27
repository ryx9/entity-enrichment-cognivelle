import React, { useCallback, useEffect, useState } from "react";
import {
  Plus,
  Search,
  LayoutGrid,
  List,
  Trash2,
  Mail,
  MessageCircle,
  ExternalLink,
  RefreshCw,
  Sparkles,
  Download,
  Calendar,
  Check,
} from "lucide-react";
import { api } from "../api";
import type { Business, BusinessDetail, TeamMember, WorkspaceMode } from "../types";
import { ScorePill, StatusBadge } from "../components/Badges";
import { Drawer } from "../components/Drawer";
import { Modal } from "../components/Modal";

const STAGES = ["New", "Researching", "Qualified", "Drafted", "Contacted", "Replied", "Won", "Lost"];

export function ClientCRM({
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
  const [view, setView] = useState<"kanban" | "list">("kanban");
  const [items, setItems] = useState<Business[]>([]);
  const [search, setSearch] = useState("");
  const [ownerFilter, setOwnerFilter] = useState("");
  const [selected, setSelected] = useState<BusinessDetail | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [newBiz, setNewBiz] = useState({ name: "", website: "", location: "", email: "", phone: "", source: "manual", notes: "" });
  const [newContact, setNewContact] = useState({ name: "", title: "", email: "", phone: "" });
  const [newFollowup, setNewFollowup] = useState({ channel: "email", notes: "", scheduled_at: "" });
  const [enriching, setEnriching] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api.getBusinesses({
        search,
        assigned_member_id: ownerFilter ? Number(ownerFilter) : undefined,
      });
      setItems(res.items);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  }, [search, ownerFilter, notify]);

  useEffect(() => {
    load();
  }, [load]);

  const openDetail = async (id: number) => {
    try {
      const detail = await api.getBusiness(id);
      setSelected(detail);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createBusiness(newBiz);
      notify("success", "Client added to CRM");
      setAddOpen(false);
      setNewBiz({ name: "", website: "", location: "", email: "", phone: "", source: "manual", notes: "" });
      await load();
      onStatsChange();
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const handleUpdate = async (id: number, patch: Record<string, unknown>) => {
    try {
      const updated = await api.patchBusiness(id, patch);
      setItems((prev) => prev.map((b) => (b.id === id ? { ...b, ...updated } : b)));
      if (selected?.id === id) setSelected(updated);
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await api.deleteBusiness(id);
      notify("info", "Client removed");
      setSelected(null);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleAddContact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    try {
      await api.addContact(selected.id, newContact);
      setNewContact({ name: "", title: "", email: "", phone: "" });
      await openDetail(selected.id);
      notify("success", "Contact added");
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const handleDraftEmail = async () => {
    if (!selected) return;
    const recipient = selected.email || selected.contacts[0]?.email || "";
    if (!recipient) {
      notify("error", "Add an email address to this client first");
      return;
    }
    try {
      await api.createClientEmail({
        business_id: selected.id,
        recipient,
        subject: `Quick idea for ${selected.name}`,
        body: `Hi ${selected.contacts[0]?.name || selected.name + " team"},\n\nI came across ${selected.name} and noticed a few ways we could help streamline your web presence and automation workflows.\n\nOpen to a quick 10-minute chat this week?\n\nBest,`,
      });
      notify("success", "Email draft queued in Outreach Queue");
      await openDetail(selected.id);
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleDraftWa = async () => {
    if (!selected) return;
    const phone = selected.phone || selected.contacts[0]?.phone || "";
    if (!phone) {
      notify("error", "Add a phone number to this client first");
      return;
    }
    try {
      await api.createWaDraft({
        business_id: selected.id,
        recipient_phone: phone,
        message: `Hi ${selected.name} team — saw your business online and wanted to share a quick idea around web & AI automation. Worth a quick chat?`,
      });
      notify("success", "WhatsApp draft queued in Outreach Queue");
      await openDetail(selected.id);
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleSyncPlaces = async () => {
    try {
      const res = await api.syncPlaces();
      notify("success", `Synced ${res.synced} Google Maps places into CRM`);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleEnrich = async () => {
    if (!selected) return;
    setEnriching(true);
    try {
      const res = await api.enrichBusiness(selected.id);
      setSelected(res.business);
      setItems((prev) => prev.map((b) => (b.id === res.business.id ? { ...b, ...res.business } : b)));
      notify(
        "success",
        `Scored ${res.scoring.score} (${res.scoring.tier}) · +${res.added_contacts} contacts`,
      );
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    } finally {
      setEnriching(false);
    }
  };

  const handleScoreAll = async () => {
    try {
      const res = await api.scoreAllBusinesses();
      notify("success", `Scored ${res.scored} businesses (${res.hot} HOT leads)`);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleAddFollowup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    try {
      await api.addFollowup(selected.id, newFollowup);
      setNewFollowup({ channel: "email", notes: "", scheduled_at: "" });
      await openDetail(selected.id);
      notify("success", "Follow-up scheduled");
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 flex-1 min-w-[240px]">
          <div className="relative flex-1 max-w-sm">
            <Search className="h-4 w-4 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input className="input pl-9 py-1.5 text-xs" placeholder="Search clients…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {mode === "team" && (
            <select className="input w-auto text-xs py-1.5" value={ownerFilter} onChange={(e) => setOwnerFilter(e.target.value)}>
              <option value="">All members</option>
              {team.map((m) => (
                <option key={m.id} value={m.id}>{m.name}</option>
              ))}
            </select>
          )}
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center rounded-lg bg-zinc-900 border border-zinc-800 p-0.5">
            <button onClick={() => setView("kanban")} className={`p-1.5 rounded-md cursor-pointer ${view === "kanban" ? "bg-indigo-600 text-white" : "text-zinc-400 hover:text-zinc-100"}`} title="Kanban">
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
            <button onClick={() => setView("list")} className={`p-1.5 rounded-md cursor-pointer ${view === "list" ? "bg-indigo-600 text-white" : "text-zinc-400 hover:text-zinc-100"}`} title="Directory">
              <List className="h-3.5 w-3.5" />
            </button>
          </div>
          <button onClick={handleScoreAll} className="btn-secondary text-xs">
            <Sparkles className="h-3.5 w-3.5 text-amber-400" /> Score Unscored
          </button>
          <button onClick={handleSyncPlaces} className="btn-secondary text-xs">
            <RefreshCw className="h-3.5 w-3.5" /> Sync Maps
          </button>
          <a href="/api/export/clients" className="btn-secondary text-xs">
            <Download className="h-3.5 w-3.5" /> CSV
          </a>
          <button onClick={() => setAddOpen(true)} className="btn-primary text-xs">
            <Plus className="h-3.5 w-3.5" /> Add Client
          </button>
        </div>
      </div>

      {view === "kanban" ? (
        <div className="flex gap-3 overflow-x-auto pb-3">
          {STAGES.slice(0, 7).map((stage) => {
            const col = items.filter((b) => (b.outreach_status || "New") === stage);
            const colValue = col.reduce((sum, b) => sum + (Number(b.deal_value) || 0), 0);
            return (
              <div
                key={stage}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  const id = Number(e.dataTransfer.getData("text/plain"));
                  if (id) handleUpdate(id, { outreach_status: stage });
                }}
                className="w-72 shrink-0 rounded-xl border border-zinc-800/80 bg-zinc-900/40 flex flex-col max-h-[68vh]"
              >
                <div className="flex items-center justify-between px-3.5 py-2.5 border-b border-zinc-800/80">
                  <span className="text-xs font-semibold text-zinc-200">{stage}</span>
                  <div className="flex items-center gap-2 text-[11px] tabular-nums">
                    {colValue > 0 && <span className="text-emerald-400 font-medium">${colValue.toLocaleString()}</span>}
                    <span className="text-zinc-500">{col.length}</span>
                  </div>
                </div>
                <div className="p-2.5 space-y-2 overflow-y-auto flex-1">
                  {col.map((b) => (
                    <div
                      key={b.id}
                      draggable
                      onDragStart={(e) => e.dataTransfer.setData("text/plain", String(b.id))}
                      onClick={() => openDetail(b.id)}
                      className="rounded-lg border border-zinc-800 bg-zinc-950/80 p-3 hover:border-indigo-500/50 transition-colors cursor-pointer"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-xs font-semibold text-zinc-100 truncate">{b.name}</div>
                        <ScorePill score={b.lead_score || b.opportunity_score} />
                      </div>
                      <div className="mt-1 flex items-center justify-between text-[11px] text-zinc-500">
                        <span className="truncate">{b.location || b.source}</span>
                        <div className="flex items-center gap-1.5 shrink-0">
                          {b.priority === "P1" && <span className="text-rose-400 font-semibold">P1</span>}
                          {(b.deal_value || 0) > 0 && <span className="text-emerald-400 tabular-nums">${(b.deal_value || 0).toLocaleString()}</span>}
                        </div>
                      </div>
                      {b.next_action && (
                        <div className="mt-1.5 text-[10px] text-indigo-300/90 truncate">→ {b.next_action}</div>
                      )}
                      {mode === "team" && b.assigned_member_name && (
                        <div className="mt-1.5 text-[10px] text-emerald-400/90">Assigned: {b.assigned_member_name}</div>
                      )}
                    </div>
                  ))}
                  {col.length === 0 && (
                    <div className="py-6 text-center text-[11px] text-zinc-600">Drop client here</div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-zinc-800 bg-zinc-900/80 text-left text-[11px] uppercase tracking-wider text-zinc-400">
                  <th className="px-4 py-3 font-medium">Business</th>
                  <th className="px-4 py-3 font-medium">Source</th>
                  <th className="px-4 py-3 font-medium">Score</th>
                  <th className="px-4 py-3 font-medium">Stage</th>
                  {mode === "team" && <th className="px-4 py-3 font-medium">Owner</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/60">
                {items.map((b) => (
                  <tr key={b.id} onClick={() => openDetail(b.id)} className="hover:bg-zinc-800/40 cursor-pointer">
                    <td className="px-4 py-3">
                      <div className="font-medium text-zinc-100">{b.name}</div>
                      <div className="text-xs text-zinc-500">{b.location || b.website || "—"}</div>
                    </td>
                    <td className="px-4 py-3 text-xs text-zinc-400">{b.source}</td>
                    <td className="px-4 py-3"><ScorePill score={b.lead_score || b.opportunity_score} /></td>
                    <td className="px-4 py-3"><StatusBadge status={b.outreach_status} /></td>
                    {mode === "team" && <td className="px-4 py-3 text-xs text-zinc-400">{b.assigned_member_name || "Unassigned"}</td>}
                  </tr>
                ))}
                {items.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-10 text-center text-xs text-zinc-500">No clients yet.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Client Detail Drawer */}
      <Drawer
        open={Boolean(selected)}
        title={selected?.name || ""}
        subtitle={selected ? `${selected.source} · ${selected.location || "No location"}` : ""}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-2">
              <select
                className="input w-auto text-xs py-1.5"
                value={selected.outreach_status || "New"}
                onChange={(e) => handleUpdate(selected.id, { outreach_status: e.target.value })}
              >
                {STAGES.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
              {mode === "team" && (
                <select
                  className="input w-auto text-xs py-1.5"
                  value={selected.assigned_member_id || ""}
                  onChange={(e) => handleUpdate(selected.id, { assigned_member_id: e.target.value ? Number(e.target.value) : null })}
                >
                  <option value="">Unassigned</option>
                  {team.map((m) => (
                    <option key={m.id} value={m.id}>{m.name}</option>
                  ))}
                </select>
              )}
              {selected.website && (
                <a href={selected.website} target="_blank" rel="noreferrer" className="btn-ghost text-xs border border-zinc-800 py-1.5">
                  <ExternalLink className="h-3.5 w-3.5" /> Website
                </a>
              )}
            </div>

            <div className="flex flex-wrap gap-2">
              <button onClick={handleEnrich} disabled={enriching} className="btn-secondary text-xs">
                <Sparkles className={`h-3.5 w-3.5 text-amber-400 ${enriching ? "animate-pulse" : ""}`} />
                {enriching ? "Enriching…" : "Enrich & Score"}
              </button>
              <button onClick={handleDraftEmail} className="btn-primary text-xs">
                <Mail className="h-3.5 w-3.5" /> Draft Email
              </button>
              <button onClick={handleDraftWa} className="btn-secondary text-xs">
                <MessageCircle className="h-3.5 w-3.5 text-emerald-400" /> Draft WhatsApp
              </button>
              <button onClick={() => handleDelete(selected.id)} className="btn-danger text-xs ml-auto">
                <Trash2 className="h-3.5 w-3.5" /> Delete
              </button>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="label">Email</label>
                <input className="input text-xs" defaultValue={selected.email || ""} onBlur={(e) => handleUpdate(selected.id, { email: e.target.value })} />
              </div>
              <div>
                <label className="label">Phone</label>
                <input className="input text-xs" defaultValue={selected.phone || ""} onBlur={(e) => handleUpdate(selected.id, { phone: e.target.value })} />
              </div>
              <div>
                <label className="label">Est. Deal Value ($)</label>
                <input
                  className="input text-xs"
                  type="number"
                  min={0}
                  defaultValue={selected.deal_value || 0}
                  onBlur={(e) => handleUpdate(selected.id, { deal_value: Number(e.target.value) || 0 })}
                />
              </div>
              <div>
                <label className="label">Priority</label>
                <select
                  className="input text-xs"
                  value={selected.priority || "P2"}
                  onChange={(e) => handleUpdate(selected.id, { priority: e.target.value })}
                >
                  <option value="P1">P1 — Critical</option>
                  <option value="P2">P2 — Normal</option>
                  <option value="P3">P3 — Low</option>
                </select>
              </div>
            </div>

            <div>
              <label className="label">Next Action</label>
              <input
                className="input text-xs"
                placeholder="e.g. Send tailored Loom demo by Friday"
                defaultValue={selected.next_action || ""}
                onBlur={(e) => handleUpdate(selected.id, { next_action: e.target.value })}
              />
            </div>

            <div>
              <label className="label">Notes</label>
              <textarea
                className="input text-xs min-h-[100px]"
                defaultValue={selected.notes || ""}
                onBlur={(e) => handleUpdate(selected.id, { notes: e.target.value })}
              />
            </div>

            <div className="space-y-2.5 pt-2 border-t border-zinc-800">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400">Contacts ({selected.contacts.length})</h3>
              {selected.contacts.map((c) => (
                <div key={c.id} className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-3 text-xs">
                  <div className="font-medium text-zinc-100">{c.name || "Unnamed"} {c.title && <span className="text-zinc-500">· {c.title}</span>}</div>
                  <div className="text-zinc-400 mt-0.5">{c.email || "—"} · {c.phone || "—"}</div>
                </div>
              ))}
              <form onSubmit={handleAddContact} className="grid grid-cols-2 gap-2 pt-2">
                <input className="input text-xs" placeholder="Contact name" required value={newContact.name} onChange={(e) => setNewContact({ ...newContact, name: e.target.value })} />
                <input className="input text-xs" placeholder="Title / role" value={newContact.title} onChange={(e) => setNewContact({ ...newContact, title: e.target.value })} />
                <input className="input text-xs" placeholder="Email" value={newContact.email} onChange={(e) => setNewContact({ ...newContact, email: e.target.value })} />
                <div className="flex gap-2">
                  <input className="input text-xs" placeholder="Phone" value={newContact.phone} onChange={(e) => setNewContact({ ...newContact, phone: e.target.value })} />
                  <button type="submit" className="btn-secondary text-xs shrink-0">Add</button>
                </div>
              </form>
            </div>

            <div className="space-y-2.5 pt-2 border-t border-zinc-800">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5" /> Follow-ups ({selected.followups.length})
              </h3>
              {selected.followups.map((f) => (
                <div key={f.id} className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-2.5 text-xs flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-zinc-200 font-medium truncate">{f.channel} · {f.notes || "Follow up"}</div>
                    <div className="text-zinc-500 text-[11px]">{f.scheduled_at || f.created_at.slice(0, 10)} · {f.status}</div>
                  </div>
                  {f.status !== "completed" && (
                    <button
                      onClick={async () => {
                        await api.patchFollowup(f.id, { status: "completed" });
                        await openDetail(selected.id);
                      }}
                      className="btn-ghost p-1 text-emerald-400"
                      title="Mark complete"
                    >
                      <Check className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              ))}
              <form onSubmit={handleAddFollowup} className="flex flex-wrap gap-2 pt-1">
                <select className="input text-xs w-28" value={newFollowup.channel} onChange={(e) => setNewFollowup({ ...newFollowup, channel: e.target.value })}>
                  <option value="email">Email</option>
                  <option value="whatsapp">WhatsApp</option>
                  <option value="call">Call</option>
                </select>
                <input className="input text-xs flex-1 min-w-[140px]" placeholder="Follow-up note…" value={newFollowup.notes} onChange={(e) => setNewFollowup({ ...newFollowup, notes: e.target.value })} />
                <input className="input text-xs w-36" type="date" value={newFollowup.scheduled_at} onChange={(e) => setNewFollowup({ ...newFollowup, scheduled_at: e.target.value })} />
                <button type="submit" className="btn-secondary text-xs shrink-0">Schedule</button>
              </form>
            </div>
          </div>
        )}
      </Drawer>

      {/* Add Client Modal */}
      <Modal open={addOpen} title="Add Client Lead" onClose={() => setAddOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-3">
          <div>
            <label className="label">Business Name *</label>
            <input className="input" required value={newBiz.name} onChange={(e) => setNewBiz({ ...newBiz, name: e.target.value })} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">Website</label>
              <input className="input" placeholder="https://…" value={newBiz.website} onChange={(e) => setNewBiz({ ...newBiz, website: e.target.value })} />
            </div>
            <div>
              <label className="label">Location</label>
              <input className="input" placeholder="Lahore / Remote" value={newBiz.location} onChange={(e) => setNewBiz({ ...newBiz, location: e.target.value })} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">Email</label>
              <input className="input" type="email" value={newBiz.email} onChange={(e) => setNewBiz({ ...newBiz, email: e.target.value })} />
            </div>
            <div>
              <label className="label">Phone / WhatsApp</label>
              <input className="input" value={newBiz.phone} onChange={(e) => setNewBiz({ ...newBiz, phone: e.target.value })} />
            </div>
          </div>
          <div>
            <label className="label">Notes</label>
            <textarea className="input min-h-[80px]" value={newBiz.notes} onChange={(e) => setNewBiz({ ...newBiz, notes: e.target.value })} />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={() => setAddOpen(false)} className="btn-ghost text-xs">Cancel</button>
            <button type="submit" className="btn-primary text-xs">Save Client</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
