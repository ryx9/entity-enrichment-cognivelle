import type {
  Business,
  BusinessDetail,
  CVProfile,
  FollowupItem,
  JobLead,
  OutreachQueueData,
  OverviewData,
  SocialPost,
  StartupLead,
  TeamMember,
  WebsiteCrawlResult,
  WorkspaceSettings,
} from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      detail = data.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  overview: () => req<OverviewData>("/api/overview"),
  getSettings: () => req<WorkspaceSettings>("/api/settings"),
  patchSettings: (patch: Partial<WorkspaceSettings>) =>
    req<WorkspaceSettings>("/api/settings", { method: "PATCH", body: JSON.stringify(patch) }),

  getProfiles: () => req<CVProfile[]>("/api/profiles"),
  saveProfile: (roleType: string, payload: { raw_yaml: string }) =>
    req<CVProfile>(`/api/profiles/${roleType}`, { method: "PUT", body: JSON.stringify(payload) }),
  uploadProfilePdf: async (roleType: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`/api/profiles/${roleType}/pdf`, { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || "Upload failed");
    }
    return res.json() as Promise<{ role_type: string; pdf_path: string; size_bytes: number }>;
  },

  getJobs: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) qs.set(k, String(v));
    });
    return req<{ total: number; items: JobLead[]; facets: { sources: { source: string; cnt: number }[]; statuses: { status: string; cnt: number }[]; last_polls: Record<string, number> } }>(`/api/jobs?${qs.toString()}`);
  },
  getJob: (id: string) => req<JobLead>(`/api/jobs/${id}`),
  createJob: (payload: Record<string, unknown>) =>
    req<JobLead>("/api/jobs", { method: "POST", body: JSON.stringify(payload) }),
  patchJob: (id: string, patch: Record<string, unknown>) =>
    req<JobLead>(`/api/jobs/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  pollJobs: (sources?: string[]) =>
    req<{ polled_at: string; results: Record<string, Record<string, unknown>> }>("/api/jobs/poll", {
      method: "POST",
      body: JSON.stringify(sources ? { sources } : {}),
    }),
  screenJobs: (limit = 40) =>
    req<{ screened: number; breakdown: Record<string, number> }>("/api/jobs/screen", {
      method: "POST",
      body: JSON.stringify({ limit }),
    }),
  draftJob: (id: string, note = "", useAi = true) =>
    req<{ id: number; subject: string; body: string; engine?: string }>(`/api/jobs/${id}/draft`, {
      method: "POST",
      body: JSON.stringify({ note, use_ai: useAi }),
    }),
  deleteJob: (id: string) => req<{ deleted: string }>(`/api/jobs/${id}`, { method: "DELETE" }),
  classifyJob: (id: string, useAi = true) =>
    req<JobLead>(`/api/jobs/${id}/classify`, { method: "POST", body: JSON.stringify({ use_ai: useAi }) }),
  batchDraftJobs: (limit = 10, useAi = false) =>
    req<{ drafted: number }>("/api/jobs/batch-draft", {
      method: "POST",
      body: JSON.stringify({ limit, use_ai: useAi }),
    }),
  runFullCycle: (includeReddit = true) =>
    req<{
      completed_at: string;
      jobs: { results: Record<string, Record<string, unknown>> };
      screen: { screened: number; breakdown: Record<string, number> };
      reddit: { count: number; error: string | null } | null;
    }>("/api/cycle/run", {
      method: "POST",
      body: JSON.stringify({ include_reddit: includeReddit }),
    }),
  runUnifiedPipeline: (opts?: Record<string, unknown>) =>
    req<{
      id: number;
      status: string;
      duration_ms: number;
      stages: Record<string, Record<string, unknown>>;
      errors: string[];
    }>("/api/pipeline/run", {
      method: "POST",
      body: JSON.stringify(opts || {}),
    }),
  getPipelineRuns: () =>
    req<{ id: number; started_at: string; finished_at: string | null; duration_ms: number; status: string; summary: { stages?: Record<string, Record<string, unknown>>; errors?: string[] } }[]>(
      "/api/pipeline/runs",
    ),
  resetDatabase: () =>
    req<{ cleared: Record<string, number> }>("/api/db/reset", {
      method: "POST",
      body: JSON.stringify({ confirm: true }),
    }),

  getStartups: (bucket = "", search = "") => {
    const qs = new URLSearchParams();
    if (bucket) qs.set("bucket", bucket);
    if (search) qs.set("search", search);
    return req<{ items: StartupLead[]; counts: Record<string, number> }>(`/api/startups?${qs.toString()}`);
  },
  patchStartup: (id: string, patch: Record<string, unknown>) =>
    req<{ lead_id: string; bucket: string; status: string; notes: string }>(`/api/startups/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  getSocialPosts: (platform = "", status = "", search = "") => {
    const qs = new URLSearchParams();
    if (platform) qs.set("platform", platform);
    if (status) qs.set("status", status);
    if (search) qs.set("search", search);
    return req<SocialPost[]>(`/api/social/posts?${qs.toString()}`);
  },
  searchReddit: (payload: { subreddits?: string[]; keywords?: string[]; query?: string; sort?: string; limit?: number }) =>
    req<{ items: SocialPost[]; count: number; error: string | null }>("/api/social/reddit/search", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  searchFacebook: (payload: { query: string; keywords?: string[]; max_results?: number }) =>
    req<{ items: SocialPost[]; count?: number; error: string | null }>("/api/social/facebook/search", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  importSocialPost: (payload: Record<string, unknown>) =>
    req<SocialPost>("/api/social/import", { method: "POST", body: JSON.stringify(payload) }),
  routeSocialPost: (id: string, target: "client" | "job" | "dismiss") =>
    req<{ routed_to: string }>(`/api/social/posts/${id}/route`, {
      method: "POST",
      body: JSON.stringify({ target }),
    }),
  deleteSocialPost: (id: string) => req<{ deleted: string }>(`/api/social/posts/${id}`, { method: "DELETE" }),
  classifySocialPost: (id: string) =>
    req<SocialPost>(`/api/social/posts/${id}/classify`, { method: "POST" }),
  classifyPendingSocial: (limit = 12) =>
    req<{ processed: number; groq_classified: number; heuristic_fallback: number }>("/api/social/classify-pending", {
      method: "POST",
      body: JSON.stringify({ limit }),
    }),
  crawlWebsite: (url: string) =>
    req<WebsiteCrawlResult>("/api/enrichment/crawl", { method: "POST", body: JSON.stringify({ url }) }),
  launchMaps: (payload: { query: string; city: string; max_results: number }) =>
    req<{ started: boolean; query?: string; error?: string }>("/api/discovery/maps", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getBusinesses: (params: Record<string, string | number | undefined> = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return req<{ items: Business[]; stages: Record<string, number>; stage_order: string[] }>(`/api/crm/businesses?${qs.toString()}`);
  },
  getBusiness: (id: number) => req<BusinessDetail>(`/api/crm/businesses/${id}`),
  createBusiness: (payload: Record<string, unknown>) =>
    req<BusinessDetail>("/api/crm/businesses", { method: "POST", body: JSON.stringify(payload) }),
  patchBusiness: (id: number, patch: Record<string, unknown>) =>
    req<BusinessDetail>(`/api/crm/businesses/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  deleteBusiness: (id: number) => req<{ deleted: number }>(`/api/crm/businesses/${id}`, { method: "DELETE" }),
  addContact: (businessId: number, payload: Record<string, unknown>) =>
    req(`/api/crm/businesses/${businessId}/contacts`, { method: "POST", body: JSON.stringify(payload) }),
  addFollowup: (businessId: number, payload: Record<string, unknown>) =>
    req<FollowupItem>(`/api/crm/businesses/${businessId}/followups`, { method: "POST", body: JSON.stringify(payload) }),
  getFollowups: (status = "") => req<FollowupItem[]>(`/api/followups${status ? `?status=${status}` : ""}`),
  patchFollowup: (id: number, patch: Record<string, unknown>) =>
    req<FollowupItem>(`/api/followups/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  deleteFollowup: (id: number) => req<{ deleted: number }>(`/api/followups/${id}`, { method: "DELETE" }),
  enrichBusiness: (businessId: number) =>
    req<{ business: BusinessDetail; scoring: { score: number; tier: string; reasons: string[]; recommended_service: string }; added_contacts: number; crawl_error: string | null }>(
      `/api/crm/businesses/${businessId}/enrich`,
      { method: "POST" },
    ),
  scoreAllBusinesses: () => req<{ scored: number; hot: number }>("/api/crm/score-all", { method: "POST" }),
  syncPlaces: () => req<{ synced: number }>("/api/crm/sync-places", { method: "POST" }),

  getTeam: () => req<TeamMember[]>("/api/team"),
  addMember: (payload: Record<string, unknown>) =>
    req<TeamMember>("/api/team", { method: "POST", body: JSON.stringify(payload) }),
  patchMember: (id: number, patch: Record<string, unknown>) =>
    req<TeamMember>(`/api/team/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  deleteMember: (id: number) => req<{ deleted: number }>(`/api/team/${id}`, { method: "DELETE" }),
  testTeamWhatsapp: (id: number) =>
    req<{ sent: boolean; phone: string }>(`/api/team/${id}/test-whatsapp`, { method: "POST" }),

  getQueue: () => req<OutreachQueueData>("/api/outreach/queue"),
  patchJobEmail: (id: number, patch: Record<string, unknown>) =>
    req(`/api/outreach/job-emails/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  sendJobEmail: (id: number) => req<{ sent: boolean; attached?: string }>(`/api/outreach/job-emails/${id}/send`, { method: "POST" }),
  sendAllJobEmails: (limit = 15) =>
    req<{ sent: number; skipped: number; failed: number; errors: string[] }>("/api/outreach/job-emails/send-all", {
      method: "POST",
      body: JSON.stringify({ limit }),
    }),
  followupJobEmail: (id: number) => req(`/api/outreach/job-emails/${id}/followup`, { method: "POST" }),
  createClientEmail: (payload: Record<string, unknown>) =>
    req("/api/outreach/client-emails", { method: "POST", body: JSON.stringify(payload) }),
  patchClientEmail: (id: string, patch: Record<string, unknown>) =>
    req(`/api/outreach/client-emails/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  sendClientEmail: (id: string) => req<{ sent: boolean }>(`/api/outreach/client-emails/${id}/send`, { method: "POST" }),
  sendAllClientEmails: (limit = 15) =>
    req<{ sent: number; skipped: number; failed: number; errors: string[] }>("/api/outreach/client-emails/send-all", {
      method: "POST",
      body: JSON.stringify({ limit }),
    }),
  createWaDraft: (payload: Record<string, unknown>) =>
    req("/api/outreach/whatsapp", { method: "POST", body: JSON.stringify(payload) }),
  patchWaDraft: (id: string, patch: Record<string, unknown>) =>
    req(`/api/outreach/whatsapp/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  sendWaDraft: (id: string) => req<{ sent: boolean }>(`/api/outreach/whatsapp/${id}/send`, { method: "POST" }),
  addSuppression: (value: string, reason = "Manual blacklist") =>
    req("/api/outreach/suppression", { method: "POST", body: JSON.stringify({ value, reason }) }),
  removeSuppression: (value: string) =>
    req(`/api/outreach/suppression/${encodeURIComponent(value)}`, { method: "DELETE" }),

  previewLegacyImport: (path?: string) =>
    req<{ exists: boolean; path: string; counts: Record<string, number> }>(
      `/api/import/legacy/preview${path ? `?path=${encodeURIComponent(path)}` : ""}`,
    ),
  runLegacyImport: (path?: string) =>
    req<{ source_path: string; imported: Record<string, number> }>("/api/import/legacy", {
      method: "POST",
      body: JSON.stringify(path ? { path } : {}),
    }),

  getServices: () => req<{ available: boolean; services: Record<string, { name: string; status: string; port: number | null; pid?: number; type: string }> }>("/api/services"),
  controlService: (name: string, action: string) =>
    req(`/api/services/${name}/${action}`, { method: "POST" }),
  getServiceLogs: (name: string) => req<{ service: string; log: string }>(`/api/services/${name}/logs`),
  getToolRuns: () => req<{ id: number; tool_name: string; status: string; error: string | null; created_at: string }[]>("/api/tool-runs"),
  agentChat: (messages: { role: "user" | "assistant"; content: string }[]) =>
    req<{ reply: string; live: boolean; model?: string }>("/api/agent/chat", {
      method: "POST",
      body: JSON.stringify({ messages }),
    }),
};
