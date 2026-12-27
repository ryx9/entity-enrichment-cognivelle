import React, { useCallback, useEffect, useState } from "react";
import {
  Check,
  Ban,
  ExternalLink,
  Trash2,
  Plus,
  MessageCircle,
  Send,
  Download,
  CornerUpRight,
  Calendar,
} from "lucide-react";
import { api } from "../api";
import type { FollowupItem, OutreachQueueData } from "../types";
import { CvBadge, StatusBadge } from "../components/Badges";

export function OutreachQueue({
  notify,
  onStatsChange,
}: {
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onStatsChange: () => void;
}) {
  const [tab, setTab] = useState<"jobs" | "client_email" | "whatsapp" | "followups" | "blacklist">("jobs");
  const [data, setData] = useState<OutreachQueueData | null>(null);
  const [followups, setFollowups] = useState<FollowupItem[]>([]);
  const [editingJobId, setEditingJobId] = useState<number | null>(null);
  const [editSubject, setEditSubject] = useState("");
  const [editBody, setEditBody] = useState("");
  const [editRecipient, setEditRecipient] = useState("");

  const [blockValue, setBlockValue] = useState("");
  const [blockReason, setBlockReason] = useState("Opt-out / do not contact");

  const load = useCallback(async () => {
    try {
      const [q, fus] = await Promise.all([api.getQueue(), api.getFollowups()]);
      setData(q);
      setFollowups(fus);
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

  const handleSendJobEmail = async (id: number) => {
    try {
      const res = await api.sendJobEmail(id);
      notify("success", res.attached ? `Sent via SMTP (attached ${res.attached})` : "Sent via SMTP");
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleQueueFollowup = async (id: number) => {
    try {
      await api.followupJobEmail(id);
      notify("success", "Follow-up draft queued for review");
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleSendClientEmail = async (id: string) => {
    try {
      await api.sendClientEmail(id);
      notify("success", "Client email sent via SMTP");
      await load();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleSendWa = async (id: string) => {
    try {
      await api.sendWaDraft(id);
      notify("success", "Dispatched via WhatsApp gateway");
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

  const pendingFollowups = followups.filter((f) => f.status !== "completed").length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 rounded-lg bg-zinc-900 border border-zinc-800 p-1">
          {[
            { id: "jobs", label: `Job & Founder (${data.job_emails.length})` },
            { id: "client_email", label: `Client Emails (${data.client_emails.length})` },
            { id: "whatsapp", label: `WhatsApp (${data.whatsapp_drafts.length})` },
            { id: "followups", label: `Follow-ups (${pendingFollowups})` },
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
        <div className="flex items-center gap-3 text-xs text-zinc-400 tabular-nums">
          <span className={data.smtp_configured ? "text-emerald-400" : "text-amber-400"}>
            {data.smtp_configured ? "SMTP ready" : "SMTP not configured"}
          </span>
          {(tab === "jobs" || tab === "client_email") && (
            <button
              onClick={async () => {
                try {
                  const res =
                    tab === "jobs"
                      ? await api.sendAllJobEmails(data.daily_cap)
                      : await api.sendAllClientEmails(data.daily_cap);
                  notify(
                    res.sent > 0 ? "success" : res.errors?.length ? "error" : "info",
                    res.errors?.length
                      ? `Sent ${res.sent}, failed ${res.failed}: ${res.errors[0]}`
                      : `Sent ${res.sent} emails (${res.skipped} skipped)`,
                  );
                  load();
                  onStatsChange();
                } catch (e) {
                  notify("error", (e as Error).message);
                }
              }}
              className="btn-primary text-xs py-1 px-2.5"
            >
              <Send className="h-3 w-3" /> Send All Pending
            </button>
          )}
          <span>
            Sent today: <span className="text-zinc-100 font-semibold">{data.sent_today}</span> / {data.daily_cap}
          </span>
          <a href="/api/export/outreach" className="btn-ghost text-xs py-1 px-2 border border-zinc-800">
            <Download className="h-3.5 w-3.5" /> CSV
          </a>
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
                        {d.kind === "followup" && <span className="badge bg-purple-500/15 text-purple-300 border border-purple-500/30">Follow-up</span>}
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
                      {d.status !== "Sent" ? (
                        <>
                          <button
                            onClick={() => handleSendJobEmail(d.id)}
                            className="btn-primary text-xs py-1 px-2.5"
                            title="Send live via SMTP (attaches matching CV PDF if uploaded)"
                          >
                            <Send className="h-3 w-3" /> Send SMTP
                          </button>
                          <button
                            onClick={() => updateJobEmail(d.id, { status: "Approved" }, "Draft approved")}
                            className="btn-secondary text-xs py-1 px-2.5 text-emerald-300"
                          >
                            <Check className="h-3.5 w-3.5" /> Approve
                          </button>
                          <button
                            onClick={() => updateJobEmail(d.id, { status: "Sent" }, "Marked as sent")}
                            className="btn-ghost text-xs py-1 px-2 border border-zinc-800"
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
                      ) : (
                        <button
                          onClick={() => handleQueueFollowup(d.id)}
                          className="btn-secondary text-xs py-1 px-2.5"
                        >
                          <CornerUpRight className="h-3.5 w-3.5" /> Queue Follow-up
                        </button>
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
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-zinc-100">{d.business_name || d.recipient} <span className="text-xs text-zinc-500">· {d.recipient}</span></div>
                    <div className="text-xs text-zinc-300 mt-0.5">{d.subject}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={d.status} />
                    {d.status !== "sent" && (
                      <>
                        <button onClick={() => handleSendClientEmail(d.id)} className="btn-primary text-xs py-1 px-2.5">
                          <Send className="h-3 w-3" /> Send SMTP
                        </button>
                        <button
                          onClick={async () => {
                            await api.patchClientEmail(d.id, { status: "sent" });
                            notify("success", "Marked client email as sent");
                            load();
                            onStatsChange();
                          }}
                          className="btn-secondary text-xs py-1 px-2.5"
                        >
                          Mark Sent
                        </button>
                      </>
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
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-sm font-semibold text-zinc-100">{w.business_name || "Client"} · {w.recipient_phone}</div>
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={w.status} />
                    {w.status !== "sent" && (
                      <button onClick={() => handleSendWa(w.id)} className="btn-primary text-xs py-1 px-2.5">
                        <Send className="h-3 w-3" /> Send Gateway
                      </button>
                    )}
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
                        className="btn-ghost text-xs py-1 px-2 border border-zinc-800"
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

      {tab === "followups" && (
        <div className="card divide-y divide-zinc-800/70">
          {followups.length === 0 ? (
            <div className="p-8 text-center text-xs text-zinc-500 flex flex-col items-center gap-2">
              <Calendar className="h-6 w-6 text-zinc-700" />
              No follow-ups scheduled yet. Open any client in CRM to schedule one.
            </div>
          ) : (
            followups.map((f) => (
              <div key={f.id} className="px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div>
                  <div className="font-medium text-zinc-100">
                    {f.business_name || "Client"} <span className="text-zinc-500">· {f.channel}</span>
                  </div>
                  <div className="text-zinc-400 mt-0.5">{f.notes || "Follow up"}</div>
                  <div className="text-zinc-500 text-[11px]">{f.scheduled_at || f.created_at.slice(0, 10)}</div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={f.status} />
                  {f.status !== "completed" && (
                    <button
                      onClick={async () => {
                        await api.patchFollowup(f.id, { status: "completed" });
                        notify("success", "Follow-up completed");
                        load();
                      }}
                      className="btn-secondary text-xs py-1 px-2 text-emerald-300"
                    >
                      <Check className="h-3.5 w-3.5" /> Done
                    </button>
                  )}
                  <button
                    onClick={async () => {
                      await api.deleteFollowup(f.id);
                      load();
                    }}
                    className="btn-ghost p-1.5 text-rose-400"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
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
