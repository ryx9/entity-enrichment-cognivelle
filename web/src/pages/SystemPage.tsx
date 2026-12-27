import React, { useCallback, useEffect, useState } from "react";
import { Database, Play, Square, Download, RefreshCw, Trash2 } from "lucide-react";
import { api } from "../api";
import { StatusBadge } from "../components/Badges";

export function SystemPage({
  notify,
  onStatsChange,
}: {
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onStatsChange: () => void;
}) {
  const [services, setServices] = useState<Record<string, { name: string; status: string; port: number | null; type: string }>>({});
  const [preview, setPreview] = useState<{ exists: boolean; path: string; counts: Record<string, number> } | null>(null);
  const [importing, setImporting] = useState(false);
  const [logText, setLogText] = useState("");
  const [logService, setLogService] = useState("");
  const [toolRuns, setToolRuns] = useState<{ id: number; tool_name: string; status: string; error: string | null; created_at: string }[]>([]);

  const load = useCallback(async () => {
    try {
      const [svc, prev, runs] = await Promise.all([
        api.getServices(),
        api.previewLegacyImport().catch(() => null),
        api.getToolRuns(),
      ]);
      setServices(svc.services || {});
      setPreview(prev);
      setToolRuns(runs);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  }, [notify]);

  useEffect(() => {
    load();
  }, [load]);

  const handleImport = async () => {
    setImporting(true);
    try {
      const res = await api.runLegacyImport();
      notify("success", `Imported ${res.imported.leads || 0} leads & ${res.imported.emails || 0} drafts from outreach.db`);
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    } finally {
      setImporting(false);
    }
  };

  const handleService = async (name: string, action: string) => {
    try {
      await api.controlService(name, action);
      notify("info", `${action} triggered for ${name}`);
      setTimeout(load, 800);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const viewLogs = async (name: string) => {
    setLogService(name);
    try {
      const res = await api.getServiceLogs(name);
      setLogText(res.log || "(no log output yet)");
    } catch (e) {
      setLogText((e as Error).message);
    }
  };

  const handleReset = async () => {
    try {
      await api.resetDatabase();
      notify("success", "Database wiped clean — ready for a fresh start");
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  return (
    <div className="space-y-6 max-w-5xl">
      {/* Clean Slate Reset */}
      <div className="card p-5 flex flex-wrap items-center justify-between gap-3 border-rose-500/20">
        <div>
          <h2 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
            <Trash2 className="h-4 w-4 text-rose-400" /> Clean Slate Database Reset
          </h2>
          <p className="text-xs text-zinc-500 mt-1">
            Wipes all jobs, leads, clients, social posts, drafts, follow-ups, and pipeline history. Keeps your settings & CV profiles intact.
          </p>
        </div>
        <button onClick={handleReset} className="btn-danger text-xs shrink-0">
          <Trash2 className="h-3.5 w-3.5" /> Reset All Data
        </button>
      </div>

      {/* Legacy outreach.db importer */}
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-zinc-100 flex items-center gap-2">
              <Database className="h-4 w-4 text-indigo-400" /> Import Legacy outreach-agent Database
            </h2>
            <p className="text-xs text-zinc-500 mt-1">
              Safely copies your existing <code className="text-zinc-300">outreach.db</code> (read-only) into the single unified SQLite database. Idempotent — safe to re-run.
            </p>
          </div>
          <button
            onClick={handleImport}
            disabled={importing || !preview?.exists}
            className="btn-primary text-xs shrink-0"
          >
            <Download className="h-3.5 w-3.5" />
            {importing ? "Importing…" : "Import Now"}
          </button>
        </div>

        {preview?.exists ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {Object.entries(preview.counts).map(([k, v]) => (
              <div key={k} className="rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2">
                <div className="text-[11px] text-zinc-500">{k}</div>
                <div className="text-base font-semibold text-zinc-100 tabular-nums">{v.toLocaleString()}</div>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-xs text-zinc-500">No legacy outreach.db detected at default path.</div>
        )}
      </div>

      {/* Scrapers & Services */}
      <div className="card p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-zinc-100">Background Scrapers & Services</h2>
          <button onClick={load} className="btn-ghost text-xs">
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
        <div className="divide-y divide-zinc-800/70">
          {Object.entries(services).map(([key, svc]) => (
            <div key={key} className="py-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="text-sm font-medium text-zinc-100 flex items-center gap-2">
                  <span>{svc.name}</span>
                  <StatusBadge status={svc.status} />
                </div>
                <div className="text-xs text-zinc-500">{key} · {svc.port ? `:${svc.port}` : svc.type}</div>
              </div>
              <div className="flex items-center gap-1.5">
                <button onClick={() => viewLogs(key)} className="btn-ghost text-xs py-1 px-2 border border-zinc-800">Logs</button>
                {svc.status === "Running" ? (
                  <button onClick={() => handleService(key, "stop")} className="btn-danger text-xs py-1 px-2.5">
                    <Square className="h-3 w-3" /> Stop
                  </button>
                ) : (
                  <button onClick={() => handleService(key, "start")} className="btn-secondary text-xs py-1 px-2.5">
                    <Play className="h-3 w-3" /> Start
                  </button>
                )}
              </div>
            </div>
          ))}
          {Object.keys(services).length === 0 && (
            <div className="py-6 text-center text-xs text-zinc-500">No background services registered.</div>
          )}
        </div>
        {logService && (
          <div className="rounded-lg border border-zinc-800 bg-zinc-950 p-3">
            <div className="text-[11px] text-zinc-400 mb-2">Recent logs: {logService}</div>
            <pre className="text-[11px] text-zinc-300 max-h-48 overflow-y-auto whitespace-pre-wrap">{logText}</pre>
          </div>
        )}
      </div>

      {/* Tool Runs */}
      <div className="card p-5 space-y-3">
        <h2 className="text-sm font-semibold text-zinc-100">Recent MCP Tool Runs</h2>
        <div className="divide-y divide-zinc-800/70">
          {toolRuns.length === 0 ? (
            <div className="py-6 text-center text-xs text-zinc-500">No MCP tool executions recorded yet.</div>
          ) : (
            toolRuns.map((r) => (
              <div key={r.id} className="py-2 flex items-center justify-between text-xs">
                <span className="font-mono text-zinc-200">{r.tool_name}</span>
                <div className="flex items-center gap-3">
                  <StatusBadge status={r.status} />
                  <span className="text-zinc-500 tabular-nums">{r.created_at.slice(0, 19).replace("T", " ")}</span>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
