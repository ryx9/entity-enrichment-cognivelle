import React from "react";

export function StatusBadge({ status }: { status: string }) {
  const s = (status || "").toLowerCase();
  let cls = "bg-zinc-800 text-zinc-300 border border-zinc-700/60";
  if (["qualified", "won", "sent", "approved", "approve", "high_intent", "running"].includes(s)) {
    cls = "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30";
  } else if (["pending review", "pending", "drafted", "draft queued", "potential", "researching", "contacted", "local draft"].includes(s)) {
    cls = "bg-amber-500/15 text-amber-300 border border-amber-500/30";
  } else if (["replied", "new", "new_startup", "founder_outreach"].includes(s)) {
    cls = "bg-indigo-500/15 text-indigo-300 border border-indigo-500/30";
  } else if (["rejected", "lost", "skipped", "error", "discarded", "dismissed", "no contact email"].includes(s)) {
    cls = "bg-rose-500/15 text-rose-300 border border-rose-500/30";
  }
  return <span className={`badge ${cls}`}>{status || "Unknown"}</span>;
}

export function ScorePill({ score }: { score: number | null | undefined }) {
  if (score === null || score === undefined) {
    return <span className="text-xs text-zinc-500">—</span>;
  }
  const cls =
    score >= 75
      ? "text-emerald-300 bg-emerald-500/15 border-emerald-500/30"
      : score >= 58
        ? "text-amber-300 bg-amber-500/15 border-amber-500/30"
        : "text-zinc-400 bg-zinc-800/80 border-zinc-700/60";
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold tabular-nums ${cls}`}>
      {score}
    </span>
  );
}

export function CvBadge({ cv }: { cv: string | null | undefined }) {
  if (!cv) return <span className="text-xs text-zinc-500">—</span>;
  const labels: Record<string, { label: string; cls: string }> = {
    ai_ml: { label: "AI/ML", cls: "bg-purple-500/15 text-purple-300 border-purple-500/30" },
    web: { label: "Web", cls: "bg-sky-500/15 text-sky-300 border-sky-500/30" },
    general: { label: "General", cls: "bg-zinc-700/40 text-zinc-300 border-zinc-600/40" },
  };
  const cfg = labels[cv] || { label: cv, cls: "bg-zinc-800 text-zinc-300 border-zinc-700" };
  return <span className={`badge border ${cfg.cls}`}>{cfg.label}</span>;
}
