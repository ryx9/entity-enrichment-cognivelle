export type PageId =
  | "dashboard"
  | "jobs"
  | "startups"
  | "clients"
  | "social"
  | "outreach"
  | "team"
  | "agent"
  | "profiles"
  | "system";

export type WorkspaceMode = "solo" | "team";

export interface WorkspaceSettings {
  workspace_mode: WorkspaceMode;
  workspace_name: string;
  operator_name: string;
  operator_email: string;
  operator_role: string;
  auto_assign_team: boolean;
  candidate_country: string | null;
  target_early_career: boolean;
  fit_threshold: number;
  daily_send_cap: number;
  follow_up_delay_days: number;
  dedupe_window_days: number;
  enabled_sources: string[];
  ats_company_slugs: { greenhouse: string[]; lever: string[]; ashby: string[] };
  role_keywords: { ai_ml: string[]; web: string[]; general: string[] };
  reddit_subreddits: string[];
  reddit_keywords: string[];
  facebook_queries: string[];
}

export interface OverviewData {
  workspace_mode: WorkspaceMode;
  workspace_name: string;
  kpis: {
    clients_total: number;
    jobs_total: number;
    jobs_qualified: number;
    jobs_no_email: number;
    jobs_personal?: number;
    jobs_cognivelle?: number;
    startups_total: number;
    social_posts: number;
    social_high_intent: number;
    pending_approvals: number;
    pending_job_emails: number;
    pending_client_emails: number;
    pending_wa: number;
    sent_today: number;
    daily_cap: number;
    active_team_members: number;
    pipeline_value?: number;
    won_value?: number;
    win_rate?: number;
    avg_job_fit?: number;
    followups_due?: number;
    groq_classified_social?: number;
  };
  client_funnel: Record<string, number>;
  p1_clients?: {
    id: number;
    name: string;
    outreach_status: string;
    deal_value: number;
    priority: string;
    next_action: string;
  }[];
  top_jobs: JobLead[];
  recent_clients: {
    id: number;
    name: string;
    website: string | null;
    location: string;
    source: string;
    outreach_status: string;
    score: number;
  }[];
  recent_social: SocialPost[];
  env_readiness: Record<string, boolean>;
}

export interface JobLead {
  id: string;
  domain: string;
  company: string;
  role: string | null;
  source: string;
  status: string;
  fit: number | null;
  cv: string | null;
  owner_member_id?: number | null;
  owner_name?: string | null;
  source_link?: string | null;
  contact_email?: string | null;
  location?: string | null;
  apply_through_source?: number;
  notes?: string | null;
  description?: string | null;
  score_reason?: string | null;
  cv_reason?: string | null;
  is_remote?: number | null;
  apply_channel?: "personal" | "cognivelle" | "" | string;
  engagement_type?: string;
  channel_reason?: string;
  classified_by?: string;
  created_at?: string;
}

export interface StartupLead extends JobLead {
  bucket: "new_startup" | "personal_project" | "unclear" | "founder_outreach";
  triage_status: string;
  triage_notes: string;
  triage_updated_at?: string;
}

export interface SocialPost {
  id: string;
  platform: "reddit" | "facebook";
  community: string;
  title: string;
  body: string;
  author: string;
  url: string;
  matched_keywords: string[];
  intent_score: number;
  intent_label: "high_intent" | "potential" | "low" | "unknown";
  status: string;
  routed_to?: string | null;
  published_at?: string;
  ai_classified?: number;
  ai_track?: string;
  ai_reason?: string;
  ai_suggested_pitch?: string;
  classified_by?: "groq" | "heuristic" | string;
}

export interface Business {
  id: number;
  name: string;
  website: string | null;
  location: string;
  source: string;
  source_url: string;
  category: string;
  phone: string;
  email: string;
  notes: string;
  outreach_status: string;
  lead_score: number;
  opportunity_score: number;
  assigned_member_id: number | null;
  assigned_member_name: string | null;
  deal_value?: number;
  priority?: "P1" | "P2" | "P3" | string;
  next_action?: string;
  contact_count?: number;
  pending_followups?: number;
  updated_at: string;
}

export interface BusinessDetail extends Business {
  contacts: { id: number; name: string; title: string; email: string; phone: string; source: string }[];
  followups: { id: number; channel: string; status: string; notes: string; scheduled_at: string | null; created_at: string }[];
  email_drafts: ClientEmailDraft[];
  whatsapp_drafts: WaDraft[];
}

export interface TeamMember {
  id: number;
  name: string;
  contact_number: string;
  role: string;
  email: string | null;
  is_active: number;
  assigned_count: number;
  active_clients?: number;
  active_jobs?: number;
  last_assigned_at: string | null;
  created_at: string;
}

export interface JobEmailDraft {
  id: number;
  lead_id: string;
  company: string;
  role: string;
  domain: string;
  source: string;
  source_link: string | null;
  fit: number | null;
  subject: string;
  original_body: string;
  final_body: string | null;
  kind: string;
  status: string;
  recipient: string;
  cv: string;
  approved_at: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface ClientEmailDraft {
  id: string;
  business_id: number | null;
  business_name?: string;
  recipient: string;
  subject: string;
  body: string;
  status: string;
  created_at: string;
  sent_at: string | null;
}

export interface WaDraft {
  id: string;
  business_id: number | null;
  business_name?: string;
  recipient_phone: string;
  message: string;
  status: string;
  wa_link: string;
  created_at: string;
  sent_at: string | null;
}

export interface SuppressionEntry {
  value: string;
  reason: string;
  added_at: string;
}

export interface OutreachQueueData {
  job_emails: JobEmailDraft[];
  client_emails: ClientEmailDraft[];
  whatsapp_drafts: WaDraft[];
  suppression: SuppressionEntry[];
  daily_cap: number;
  sent_today: number;
  smtp_configured?: boolean;
}

export interface FollowupItem {
  id: number;
  business_id: number;
  business_name?: string;
  business_email?: string;
  business_phone?: string;
  channel: string;
  status: string;
  notes: string;
  scheduled_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface WebsiteCrawlResult {
  url: string;
  title: string;
  description: string;
  emails: string[];
  phones: string[];
  socials: Record<string, string>;
  tech_stack: string[];
  has_booking: boolean;
  has_whatsapp: boolean;
  text_sample: string;
}

export interface CVProfile {
  role_type: "ai_ml" | "web" | "general";
  yaml_path: string;
  pdf_exists: boolean;
  pdf_path: string | null;
  raw_yaml: string;
  profile: {
    role_type: string;
    name: string;
    summary: string;
    skills: string[];
    projects: { name: string; one_liner?: string; measurable_result?: string; link?: string }[];
    links: string[];
  };
}
