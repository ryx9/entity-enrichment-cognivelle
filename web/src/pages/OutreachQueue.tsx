import React, { useCallback, useEffect, useState } from "react";
import { Check, Ban, ExternalLink, Trash2, Plus, MessageCircle } from "lucide-react";
import { api } from "../api";
import type { OutreachQueueData } from "../types";
import { CvBadge, StatusBadge } from "../components/Badges";

export function OutreachQueue({
  notify,
  onStatsChange,
}: {
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onStatsChange: () => void;
}) {
  const [tab, setTab] = useState<"jobs" | "client_email" | "whatsapp" | "blacklist">("jobs");
  const [data, setData] = useState<OutreachQueueData | null>(null);
  const [editingJobId, setEditingJobId] = useState<number | null>(null);
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editRecipient, setEditRecipient] = useState("");

  const [blockValue, setBlockValue] = useState("");
  const [blockReason, setBlockReason] = useState("Opt-out / do not contact");

  const load = useCallback(async () => {
    try {
      const q = await api.getQueue();
      setData(q);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  }, [notify]);

  useEffect(() => {
    load();
  }, [load]);

  const updateJobEmail = async (id: number, patch: Record<string, unknown>, msg: string) => {
    try {
      await api.patchJobEmail(id, patch);
      notify("success", msg);
      setEditingJobId(null);
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleAddBlock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!blockValue.trim()) return;
    try {
      await api.addSuppression(blockValue.trim(), blockReason);
      setBlockValue("");
      notify("success", "Added to suppression list");
      await load();
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  if (!data) return <div className="p-8 text-xs text-zinc-500">Loading outreach queue…</div>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 rounded-lg bg-zinc-900 border border-zinc-800 p-1">
          {[
            { id: "jobs", label: `Job & Founder Emails (${data.job_emails.length})` },
            { id: "client_email", label: `Client Emails (${data.client_emails.length})` },
            { id: "whatsapp", label: `WhatsApp (${data.whatsapp_drafts.length})` },
            { id: "blacklist", label: `Blacklist (${data.suppression.length})` },
          ].map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id as typeof tab)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium cursor-pointer ${
                tab === t.id ? "bg-indigo-600 text-white" : "text-zinc-400 hover:text-zinc-100"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
        <div className="text-xs text-zinc-400 tabular-nums">
          Sent today: <span className="text-zinc-100 font-semibold">{data.sent_today}</span> / {data.daily_cap}
        </div>
      </div>

      {tab === "jobs" && (
        <div className="space-y-3">
          {data.job_emails.length === 0 ? (
            <div className="card p-10 text-center text-xs text-zinc-500">No job/founder drafts yet. Generate one from Remote Jobs or Startups.</div>
          ) : (
            data.job_emails.map((d) => {
              const isEditing = editingJobId === d.id;
              return (
                <div key={d.id} className="card p-4 space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-zinc-100">{d.company}</span>
                        <span className="text-xs text-zinc-400">{d.role}</span>
                        <CvBadge cv={d.cv} />
                        <StatusBadge status={d.status} />
                      </div>
                      <div className="text-xs text-zinc-500 mt-0.5 flex items-center gap-2">
                        <span>To: {d.recipient || "(add recipient)"}</span>
                        {d.source_link && (
                          <a href={d.source_link} target="_blank" rel="noreferrer" className="text-indigo-400 hover:underline inline-flex items-center gap-1">
                            Source <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {!isEditing && (
                        <button
                          onClick={() => {
                            setEditingJobId(d.id);
                            setEditSubject(d.subject);
                            setEditBody(d.final_body || d.original_body);
                            setEditRecipient(d.recipient || "");
                          }}
                          className="btn-ghost text-xs py-1 px-2 border border-zinc-800"
                        >
                          Edit
                        </button>
                      )}
                      {d.status !== "Sent" && (
                        <>
                          <button
                            onClick={() => updateJobEmail(d.id, { status: "Approved" }, "Draft approved")}
                            className="btn-secondary text-xs py-1 px-2.5 text-emerald-300"
                          >
                            <Check className="h-3.5 w-3.5" /> Approve
                          </button>
                          <button
                            onClick={() => updateJobEmail(d.id, { status: "Sent" }, "Marked as sent")}
                            className="btn-primary text-xs py-1 px-2.5"
                          >
                            Mark Sent
                          </button>
                          <button
                            onClick={() => updateJobEmail(d.id, { status: "Rejected" }, "Draft rejected")}
                            className="btn-danger text-xs py-1 px-2"
                          >
                            <Ban className="h-3.5 w-3.5" />
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {isEditing ? (
                    <div className="space-y-2.5 pt-2 border-t border-zinc-800">
                      <input className="input text-xs" placeholder="Recipient email" value={editRecipient} onChange={(e) => setEditRecipient(e.target.value)} />
                      <input className="input text-xs" placeholder="Subject" value={editSubject} onChange={(e) => setEditSubject(e.target.value)} />
                      <textarea className="input text-xs min-h-[140px]" value={editBody} onChange={(e) => setEditBody(e.target.value)} />
                      <div className="flex justify-end gap-2">
                        <button onClick={() => setEditingJobId(null)} className="btn-ghost text-xs">Cancel</button>
                        <button
                          onClick={() => updateJobEmail(d.id, { recipient: editRecipient, subject: editSubject, body: editBody }, "Draft saved")}
                          className="btn-primary text-xs"
                        >
                          Save Changes
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="rounded-lg bg-zinc-950/70 border border-zinc-800/80 p-3 text-xs space-y-1">
                      <div className="font-medium text-zinc-200">{d.subject}</div>
                      <pre className="text-zinc-400 whitespace-pre-wrap font-sans leading-relaxed">{d.final_body || d.original_body}</pre>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}

      {tab === "client_email" && (
        <div className="space-y-3">
          {data.client_emails.length === 0 ? (
            <div className="card p-10 text-center text-xs text-zinc-500">No client email drafts yet. Draft one from Client CRM.</div>
          ) : (
            data.client_emails.map((d) => (
              <div key={d.id} className="card p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-zinc-100">{d.business_name || d.recipient} <span className="text-xs text-zinc-500">· {d.recipient}</span></div>
                    <div className="text-xs text-zinc-300 mt-0.5">{d.subject}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={d.status} />
                    {d.status !== "sent" && (
                      <button
                        onClick={async () => {
                          await api.patchClientEmail(d.id, { status: "sent" });
                          notify("success", "Marked client email as sent");
                          load();
                          onStatsChange();
                        }}
                        className="btn-primary text-xs py-1 px-2.5"
                      >
                        Mark Sent
                      </button>
                    )}
                  </div>
                </div>
                <pre className="rounded-lg bg-zinc-950/70 border border-zinc-800/80 p-3 text-xs text-zinc-400 whitespace-pre-wrap font-sans">{d.body}</pre>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "whatsapp" && (
        <div className="space-y-3">
          {data.whatsapp_drafts.length === 0 ? (
            <div className="card p-10 text-center text-xs text-zinc-500">No WhatsApp drafts yet. Draft one from Client CRM.</div>
          ) : (
            data.whatsapp_drafts.map((w) => (
              <div key={w.id} className="card p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-zinc-100">{w.business_name || "Client"} · {w.recipient_phone}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={w.status} />
                    {w.wa_link && (
                      <a href={w.wa_link} target="_blank" rel="noreferrer" className="btn-secondary text-xs py-1 px-2.5 text-emerald-300">
                        <MessageCircle className="h-3.5 w-3.5" /> Open wa.me
                      </a>
                    )}
                    {w.status !== "sent" && (
                      <button
                        onClick={async () => {
                          await api.patchWaDraft(w.id, { status: "sent" });
                          notify("success", "Marked WhatsApp draft as sent");
                          load();
                          onStatsChange();
                        }}
                        className="btn-primary text-xs py-1 px-2.5"
                      >
                        Mark Sent
                      </button>
                    )}
                  </div>
                </div>
                <div className="rounded-lg bg-zinc-950/70 border border-zinc-800/80 p-3 text-xs text-zinc-300">{w.message}</div>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "blacklist" && (
        <div className="space-y-4">
          <form onSubmit={handleAddBlock} className="card p-4 flex flex-wrap gap-2.5">
            <input className="input text-xs flex-1 min-w-[200px]" placeholder="Domain or email (e.g. acme.com)" value={blockValue} onChange={(e) => setBlockValue(e.target.value)} />
            <input className="input text-xs w-56" placeholder="Reason" value={blockReason} onChange={(e) => setBlockReason(e.target.value)} />
            <button type="submit" className="btn-danger text-xs">
              <Plus className="h-3.5 w-3.5" /> Suppress
            </button>
          </form>
          <div className="card divide-y divide-zinc-800/70">
            {data.suppression.length === 0 ? (
              <div className="p-8 text-center text-xs text-zinc-500">No suppressed domains or emails.</div>
            ) : (
              data.suppression.map((s) => (
                <div key={s.value} className="px-4 py-3 flex items-center justify-between gap-2 text-xs">
                  <div>
                    <div className="font-medium text-zinc-200">{s.value}</div>
                    <div className="text-zinc-500">{s.reason}</div>
                  </div>
                  <button
                    onClick={async () => {
                      await api.removeSuppression(s.value);
                      notify("info", `Removed ${s.value} from blacklist`);
                      load();
                    }}
                    className="btn-ghost p-1.5 text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
