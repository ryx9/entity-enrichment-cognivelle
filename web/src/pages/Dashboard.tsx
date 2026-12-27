import React, { useState } from "react";
import {
  Briefcase,
  Building2,
  Radar,
  Rocket,
  Send,
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  ExternalLink,
  Play,
} from "lucide-react";
import { api } from "../api";
import type { OverviewData, PageId } from "../types";
import { CvBadge, ScorePill, StatusBadge } from "../components/Badges";

export function Dashboard({
  data,
  onNavigate,
  onRefresh,
  notify,
}: {
  data: OverviewData | null;
  onNavigate: (page: PageId) => void;
  onRefresh?: () => void;
  notify?: (kind: "success" | "error" | "info", text: string) => void;
}) {
  const [runningCycle, setRunningCycle] = useState(false);

  const handleRunCycle = async () => {
    setRunningCycle(true);
    try {
      const res = await api.runFullCycle(true);
      const addedJobs = Object.values(res.jobs.results).reduce((acc, v) => acc + (Number(v.new) || 0), 0);
      notify?.(
        "success",
        `Cycle done — ${addedJobs} new jobs, ${res.screen.screened} scored, ${res.reddit?.count || 0} Reddit posts`,
      );
      onRefresh?.();
    } catch (e) {
      notify?.("error", (e as Error).message);
    } finally {
      setRunningCycle(false);
    }
  };
  if (!data) {
    return <div className="p-8 text-sm text-zinc-400">Loading command center…</div>;
  }
  const { kpis, client_funnel, top_jobs, recent_clients, recent_social, env_readiness } = data;
  const capPct = Math.min(100, Math.round((kpis.sent_today / Math.max(1, kpis.daily_cap)) * 100));

  const stats = [
    {
      label: "Remote Jobs",
      value: kpis.jobs_total,
      sub: `${kpis.jobs_qualified} qualified · ${kpis.jobs_no_email} no email`,
      icon: Briefcase,
      color: "text-indigo-400",
      page: "jobs" as PageId,
    },
    {
      label: "Client CRM",
      value: kpis.clients_total,
      sub: `${client_funnel.Qualified || 0} qualified · ${client_funnel.Won || 0} won`,
      icon: Building2,
      color: "text-emerald-400",
      page: "clients" as PageId,
    },
    {
      label: "Social Leads",
      value: kpis.social_posts,
      sub: `${kpis.social_high_intent} high-intent ready`,
      icon: Radar,
      color: "text-sky-400",
      page: "social" as PageId,
    },
    {
      label: "Outreach Queue",
      value: kpis.pending_approvals,
      sub: `${kpis.pending_job_emails} jobs · ${kpis.pending_client_emails} email · ${kpis.pending_wa} WA`,
      icon: Send,
      color: "text-amber-400",
      page: "outreach" as PageId,
    },
  ];

  const funnelOrder = ["New", "Researching", "Qualified", "Drafted", "Contacted", "Replied", "Won"];
  const maxFunnel = Math.max(1, ...funnelOrder.map((s) => client_funnel[s] || 0));

  return (
    <div className="space-y-6">
      {/* KPI cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {stats.map((s) => {
          const Icon = s.icon;
          return (
            <button
              key={s.label}
              onClick={() => onNavigate(s.page)}
              className="card p-5 text-left hover:border-zinc-700 transition-colors cursor-pointer group"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-zinc-400">{s.label}</span>
                <Icon className={`h-4 w-4 ${s.color}`} />
              </div>
              <div className="mt-2.5 text-3xl font-semibold text-zinc-100 tabular-nums">{s.value}</div>
              <div className="mt-1.5 flex items-center justify-between text-xs text-zinc-500">
                <span className="truncate">{s.sub}</span>
                <ArrowRight className="h-3.5 w-3.5 opacity-0 group-hover:opacity-100 transition-opacity text-zinc-300 shrink-0" />
              </div>
            </button>
          );
        })}
      </div>

      {/* Quick actions + Daily send cap + Environment readiness */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="card p-5 lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-zinc-100">Quick Actions</h2>
            <button
              onClick={handleRunCycle}
              disabled={runningCycle}
              className="btn-primary text-xs py-1.5 px-3"
            >
              <Play className={`h-3 w-3 ${runningCycle ? "animate-pulse" : ""}`} />
              {runningCycle ? "Running Cycle…" : "Run Full Cycle"}
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            <button onClick={() => onNavigate("jobs")} className="btn-secondary justify-start text-xs py-2.5">
              <Briefcase className="h-3.5 w-3.5 text-indigo-400" /> Poll Jobs
            </button>
            <button onClick={() => onNavigate("social")} className="btn-secondary justify-start text-xs py-2.5">
              <Radar className="h-3.5 w-3.5 text-sky-400" /> Search Reddit
            </button>
            <button onClick={() => onNavigate("startups")} className="btn-secondary justify-start text-xs py-2.5">
              <Rocket className="h-3.5 w-3.5 text-purple-400" /> Startups
            </button>
            <button onClick={() => onNavigate("outreach")} className="btn-secondary justify-start text-xs py-2.5">
              <Send className="h-3.5 w-3.5 text-amber-400" /> Review Queue
            </button>
          </div>
          <div className="mt-5 pt-4 border-t border-zinc-800/80">
            <div className="flex items-center justify-between text-xs mb-1.5">
              <span className="text-zinc-400">Daily outreach send cap</span>
              <span className="text-zinc-200 font-medium tabular-nums">
                {kpis.sent_today} / {kpis.daily_cap} sent today
              </span>
            </div>
            <div className="h-2 rounded-full bg-zinc-800 overflow-hidden">
              <div
                className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-emerald-500 transition-all"
                style={{ width: `${capPct}%` }}
              />
            </div>
          </div>
        </div>

        <div className="card p-5">
          <h2 className="text-sm font-semibold text-zinc-100 mb-3">Integrations Status</h2>
          <div className="space-y-2.5">
            {[
              { key: "groq", label: "Groq LLM Keys", hint: "AI chat & scoring boost" },
              { key: "search_router", label: "Exa / Firecrawl / Tavily", hint: "Live Facebook web search" },
              { key: "smtp", label: "SMTP Email Sender", hint: "Direct client outreach" },
              { key: "product_hunt", label: "Product Hunt Token", hint: "Optional startup feed" },
            ].map((it) => {
              const ok = env_readiness[it.key];
              return (
                <div key={it.key} className="flex items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <div className="text-zinc-200 font-medium truncate">{it.label}</div>
                    <div className="text-zinc-500 text-[11px] truncate">{it.hint}</div>
                  </div>
                  {ok ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                  ) : (
                    <AlertTriangle className="h-4 w-4 text-amber-500/80 shrink-0" />
                  )}
                </div>
              );
            })}
          </div>
          <button
            onClick={() => onNavigate("system")}
            className="btn-ghost w-full mt-3 text-xs border border-zinc-800"
          >
            Manage Services & Import
          </button>
        </div>
      </div>

      {/* Pipeline Funnel + Top Jobs */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="card p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-zinc-100">Top Remote Job Matches</h2>
            <button onClick={() => onNavigate("jobs")} className="text-xs text-indigo-400 hover:text-indigo-300 cursor-pointer">
              View all →
            </button>
          </div>
          {top_jobs.length === 0 ? (
            <div className="py-8 text-center text-xs text-zinc-500">
              No jobs imported yet. Open <button onClick={() => onNavigate("jobs")} className="underline text-indigo-400 cursor-pointer">Remote Jobs</button> to poll sources or <button onClick={() => onNavigate("system")} className="underline text-indigo-400 cursor-pointer">import your legacy outreach.db</button>.
            </div>
          ) : (
            <div className="divide-y divide-zinc-800/70">
              {top_jobs.map((j) => (
                <div key={j.id} className="py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-zinc-100 truncate">{j.role || "Role"}</div>
                    <div className="text-xs text-zinc-400 truncate">
                      {j.company} · <span className="text-zinc-500">{j.source}</span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <CvBadge cv={j.cv} />
                    <ScorePill score={j.fit} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-zinc-100">Client Pipeline Funnel</h2>
            <button onClick={() => onNavigate("clients")} className="text-xs text-indigo-400 hover:text-indigo-300 cursor-pointer">
              Open CRM →
            </button>
          </div>
          <div className="space-y-2.5">
            {funnelOrder.map((stage) => {
              const count = client_funnel[stage] || 0;
              const pct = Math.round((count / maxFunnel) * 100);
              return (
                <div key={stage} className="flex items-center gap-3 text-xs">
                  <span className="w-24 text-zinc-400 shrink-0">{stage}</span>
                  <div className="flex-1 h-2 rounded-full bg-zinc-800/90 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-indigo-500/80 transition-all"
                      style={{ width: `${count ? Math.max(4, pct) : 0}%` }}
                    />
                  </div>
                  <span className="w-8 text-right text-zinc-200 font-medium tabular-nums">{count}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Recent Clients + Social Signals */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="card p-5">
          <h2 className="text-sm font-semibold text-zinc-100 mb-3">Recent Clients</h2>
          {recent_clients.length === 0 ? (
            <div className="py-6 text-center text-xs text-zinc-500">No clients yet — add one in Client CRM or route a Reddit/FB lead.</div>
          ) : (
            <div className="divide-y divide-zinc-800/70">
              {recent_clients.map((c) => (
                <div key={c.id} className="py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-zinc-100 truncate">{c.name}</div>
                    <div className="text-xs text-zinc-500 truncate">{c.location || c.source}</div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <ScorePill score={c.score} />
                    <StatusBadge status={c.outreach_status} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card p-5">
          <h2 className="text-sm font-semibold text-zinc-100 mb-3">High-Intent Social Signals</h2>
          {recent_social.length === 0 ? (
            <div className="py-6 text-center text-xs text-zinc-500">Run a live Reddit or Facebook search to populate signals.</div>
          ) : (
            <div className="divide-y divide-zinc-800/70">
              {recent_social.map((p) => (
                <div key={p.id} className="py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-zinc-100 truncate flex items-center gap-1.5">
                      <span className="truncate">{p.title}</span>
                      {p.url && (
                        <a href={p.url} target="_blank" rel="noreferrer" className="text-zinc-500 hover:text-indigo-400 shrink-0">
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                    <div className="text-xs text-zinc-500 truncate">{p.platform} · {p.community}</div>
                  </div>
                  <ScorePill score={p.intent_score} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
