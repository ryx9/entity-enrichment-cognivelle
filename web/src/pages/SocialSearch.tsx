import React, { useCallback, useEffect, useState } from "react";
import {
  Search,
  ExternalLink,
  Building2,
  Briefcase,
  X,
  Plus,
  Globe,
  MapPin,
  Trash2,
  Download,
  CheckCircle2,
  AlertCircle,
  Sparkles,
  Copy,
} from "lucide-react";
import { api } from "../api";
import type { SocialPost, WebsiteCrawlResult } from "../types";
import { ScorePill, StatusBadge } from "../components/Badges";

export function SocialSearch({
  notify,
  onStatsChange,
}: {
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onStatsChange: () => void;
}) {
  const [tab, setTab] = useState<"reddit" | "facebook" | "maps" | "crawler">("reddit");
  const [subreddits, setSubreddits] = useState("forhire, remotejs, remotepython, SaaS, Entrepreneur, AI_Agents");
  const [keywords, setKeywords] = useState("hiring, looking for, developer, website, ai, automation, react, fastapi");
  const [redditQuery, setRedditQuery] = useState("");
  const [fbQuery, setFbQuery] = useState('site:facebook.com/groups "looking for a developer" OR "need a website"');
  const [loading, setLoading] = useState(false);

  // Maps state
  const [mapsQuery, setMapsQuery] = useState("");
  const [mapsCity, setMapsCity] = useState("");
  const [mapsMax, setMapsMax] = useState(20);
  const [mapsResult, setMapsResult] = useState<string>("");

  // Crawler state
  const [crawlUrl, setCrawlUrl] = useState("");
  const [crawlData, setCrawlData] = useState<WebsiteCrawlResult | null>(null);

  const [posts, setPosts] = useState<SocialPost[]>([]);
  const [filterStatus, setFilterStatus] = useState("new");
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteForm, setPasteForm] = useState({ community: "", author: "", url: "", title: "", body: "" });

  const loadPosts = useCallback(async () => {
    try {
      const list = await api.getSocialPosts("", filterStatus === "all" ? "" : filterStatus);
      setPosts(list);
    } catch (e) {
      notify("error", (e as Error).message);
    }
  }, [filterStatus, notify]);

  useEffect(() => {
    loadPosts();
    api.getSettings().then((s) => {
      if (s.reddit_subreddits?.length) setSubreddits(s.reddit_subreddits.join(", "));
      if (s.reddit_keywords?.length) setKeywords(s.reddit_keywords.join(", "));
      if (s.facebook_queries?.[0]) setFbQuery(s.facebook_queries[0]);
    }).catch(() => undefined);
  }, [loadPosts]);

  const handleSearchReddit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await api.searchReddit({
        subreddits: subreddits.split(",").map((s) => s.trim()).filter(Boolean),
        keywords: keywords.split(",").map((s) => s.trim()).filter(Boolean),
        query: redditQuery,
      });
      if (res.error) notify("error", res.error);
      else notify("success", `Fetched ${res.count} Reddit posts & scored intent`);
      await loadPosts();
      onStatsChange();
    } catch (err) {
      notify("error", (err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const handleSearchFacebook = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await api.searchFacebook({
        query: fbQuery,
        keywords: keywords.split(",").map((s) => s.trim()).filter(Boolean),
      });
      if (res.error) notify("info", res.error);
      else notify("success", `Found ${res.count || 0} Facebook matches`);
      await loadPosts();
      onStatsChange();
    } catch (err) {
      notify("error", (err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const handleMapsLaunch = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setMapsResult("");
    try {
      const res = await api.launchMaps({ query: mapsQuery, city: mapsCity, max_results: mapsMax });
      if (res.started) {
        setMapsResult(`Launched pymapscraper for "${res.query}". Results will sync into Client CRM via "Sync Maps".`);
        notify("success", "Google Maps scraper launched");
      } else {
        setMapsResult(res.error || "Unable to launch scraper.");
        notify("error", res.error || "Unable to launch scraper");
      }
    } catch (err) {
      notify("error", (err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const handleCrawl = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setCrawlData(null);
    try {
      const res = await api.crawlWebsite(crawlUrl);
      setCrawlData(res);
      notify("success", `Extracted ${res.emails.length} emails & ${res.phones.length} phones`);
    } catch (err) {
      notify("error", (err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveCrawlToCrm = async () => {
    if (!crawlData) return;
    try {
      await api.createBusiness({
        name: crawlData.title || new URL(crawlData.url).hostname,
        website: crawlData.url,
        email: crawlData.emails[0] || "",
        phone: crawlData.phones[0] || "",
        source: "website_crawl",
        notes: `${crawlData.description}\nTech: ${crawlData.tech_stack.join(", ")}\nBooking: ${crawlData.has_booking ? "yes" : "no"} · WhatsApp: ${crawlData.has_whatsapp ? "yes" : "no"}`,
      });
      notify("success", "Saved to Client CRM");
      onStatsChange();
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const handlePaste = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const p = tab === "reddit" ? "reddit" : "facebook";
      await api.importSocialPost({ platform: p, ...pasteForm });
      notify("success", "Post analyzed & added to queue");
      setPasteForm({ community: "", author: "", url: "", title: "", body: "" });
      setPasteOpen(false);
      await loadPosts();
      onStatsChange();
    } catch (err) {
      notify("error", (err as Error).message);
    }
  };

  const handleRoute = async (id: string, target: "client" | "job" | "dismiss") => {
    try {
      await api.routeSocialPost(id, target);
      notify(
        target === "dismiss" ? "info" : "success",
        target === "client" ? "Sent to Client CRM" : target === "job" ? "Sent to Remote Jobs" : "Dismissed",
      );
      await loadPosts();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteSocialPost(id);
      setPosts((prev) => prev.filter((p) => p.id !== id));
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  const handleClassifyPending = async () => {
    setLoading(true);
    try {
      const res = await api.classifyPendingSocial(12);
      notify(
        res.groq_classified > 0 ? "success" : "info",
        `Classified ${res.processed} posts (${res.groq_classified} via Groq, ${res.heuristic_fallback} heuristic)`,
      );
      await loadPosts();
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const handleClassifyOne = async (id: string) => {
    try {
      const updated = await api.classifySocialPost(id);
      setPosts((prev) => prev.map((p) => (p.id === id ? updated : p)));
      notify(
        updated.classified_by === "groq" ? "success" : "info",
        updated.classified_by === "groq"
          ? `Groq classified: ${updated.ai_track || "lead"} (${updated.intent_score})`
          : updated.ai_reason || "Heuristic score kept",
      );
      onStatsChange();
    } catch (e) {
      notify("error", (e as Error).message);
    }
  };

  return (
    <div className="space-y-5">
      {/* Unified Discovery Console */}
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1 rounded-lg bg-zinc-950 border border-zinc-800 p-1">
            {[
              { id: "reddit", label: "Reddit Live" },
              { id: "facebook", label: "Facebook" },
              { id: "maps", label: "Google Maps" },
              { id: "crawler", label: "Website Crawler" },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id as typeof tab)}
                className={`rounded-md px-3.5 py-1.5 text-xs font-medium cursor-pointer ${
                  tab === t.id ? "bg-indigo-600 text-white" : "text-zinc-400 hover:text-zinc-100"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          {(tab === "reddit" || tab === "facebook") && (
            <button onClick={() => setPasteOpen((v) => !v)} className="btn-secondary text-xs">
              <Plus className="h-3.5 w-3.5" /> Paste Post Manually
            </button>
          )}
        </div>

        {tab === "reddit" && (
          <form onSubmit={handleSearchReddit} className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="label">Subreddits (comma-separated)</label>
              <input className="input text-xs" value={subreddits} onChange={(e) => setSubreddits(e.target.value)} />
            </div>
            <div>
              <label className="label">Search query (optional)</label>
              <input className="input text-xs" placeholder="e.g. hiring react OR automation" value={redditQuery} onChange={(e) => setRedditQuery(e.target.value)} />
            </div>
            <div className="flex flex-col justify-end">
              <button type="submit" disabled={loading} className="btn-primary text-xs w-full">
                <Search className="h-3.5 w-3.5" /> {loading ? "Searching Reddit…" : "Fetch Reddit Posts"}
              </button>
            </div>
            <div className="md:col-span-3">
              <label className="label">Intent scoring keywords</label>
              <input className="input text-xs" value={keywords} onChange={(e) => setKeywords(e.target.value)} />
            </div>
          </form>
        )}

        {tab === "facebook" && (
          <form onSubmit={handleSearchFacebook} className="space-y-3">
            <div className="flex flex-col sm:flex-row gap-2.5">
              <input
                className="input text-xs flex-1"
                value={fbQuery}
                onChange={(e) => setFbQuery(e.target.value)}
                placeholder='site:facebook.com/groups "need a developer"'
              />
              <button type="submit" disabled={loading} className="btn-primary text-xs shrink-0">
                <Search className="h-3.5 w-3.5" /> {loading ? "Searching…" : "Search Facebook"}
              </button>
            </div>
            <p className="text-[11px] text-zinc-500">
              Uses your Exa / Firecrawl / Tavily router key from <code className="text-zinc-400">mcp/.env</code>. For private Facebook groups, click <strong className="text-zinc-300">Paste Post Manually</strong> to analyze & route instantly.
            </p>
          </form>
        )}

        {tab === "maps" && (
          <form onSubmit={handleMapsLaunch} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
              <div className="sm:col-span-2">
                <label className="label">Business Category / Query</label>
                <input className="input text-xs" required placeholder="e.g. dental clinics, real estate agencies" value={mapsQuery} onChange={(e) => setMapsQuery(e.target.value)} />
              </div>
              <div>
                <label className="label">City</label>
                <input className="input text-xs" placeholder="e.g. Lahore, Dubai" value={mapsCity} onChange={(e) => setMapsCity(e.target.value)} />
              </div>
              <div>
                <label className="label">Max Results</label>
                <input className="input text-xs" type="number" min={5} max={100} value={mapsMax} onChange={(e) => setMapsMax(Number(e.target.value))} />
              </div>
            </div>
            <div className="flex items-center gap-3">
              <button type="submit" disabled={loading} className="btn-primary text-xs">
                <MapPin className="h-3.5 w-3.5" /> {loading ? "Launching…" : "Launch pymapscraper"}
              </button>
              <span className="text-[11px] text-zinc-500">Once scraped, click <strong>Sync Maps</strong> in Client CRM to import & score.</span>
            </div>
            {mapsResult && (
              <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 text-xs text-zinc-300">{mapsResult}</div>
            )}
          </form>
        )}

        {tab === "crawler" && (
          <div className="space-y-4">
            <form onSubmit={handleCrawl} className="flex flex-col sm:flex-row gap-2.5">
              <input
                className="input text-xs flex-1"
                required
                placeholder="https://example-business.com"
                value={crawlUrl}
                onChange={(e) => setCrawlUrl(e.target.value)}
              />
              <button type="submit" disabled={loading} className="btn-primary text-xs shrink-0">
                <Globe className="h-3.5 w-3.5" /> {loading ? "Crawling…" : "Extract Contacts & Signals"}
              </button>
            </form>
            {crawlData && (
              <div className="rounded-xl border border-zinc-800 bg-zinc-950/70 p-4 space-y-3 text-xs">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-sm font-semibold text-zinc-100">{crawlData.title || crawlData.url}</div>
                    <div className="text-zinc-500 mt-0.5">{crawlData.description || crawlData.url}</div>
                  </div>
                  <button onClick={handleSaveCrawlToCrm} className="btn-primary text-xs shrink-0">
                    <Building2 className="h-3.5 w-3.5" /> Save to CRM
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-zinc-800/80">
                  <div>
                    <span className="text-zinc-500 block mb-1">Emails found ({crawlData.emails.length})</span>
                    <div className="text-zinc-200">{crawlData.emails.join(", ") || "None"}</div>
                  </div>
                  <div>
                    <span className="text-zinc-500 block mb-1">Phones found ({crawlData.phones.length})</span>
                    <div className="text-zinc-200">{crawlData.phones.join(", ") || "None"}</div>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-zinc-800/80">
                  <span className={`inline-flex items-center gap-1 ${crawlData.has_booking ? "text-emerald-400" : "text-amber-400"}`}>
                    {crawlData.has_booking ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertCircle className="h-3.5 w-3.5" />}
                    {crawlData.has_booking ? "Has booking CTA" : "Missing booking CTA"}
                  </span>
                  <span className={`inline-flex items-center gap-1 ${crawlData.has_whatsapp ? "text-emerald-400" : "text-amber-400"}`}>
                    {crawlData.has_whatsapp ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertCircle className="h-3.5 w-3.5" />}
                    {crawlData.has_whatsapp ? "Has WhatsApp CTA" : "Missing WhatsApp CTA"}
                  </span>
                  {crawlData.tech_stack.length > 0 && (
                    <span className="text-zinc-400">Tech: {crawlData.tech_stack.join(", ")}</span>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {pasteOpen && (tab === "reddit" || tab === "facebook") && (
          <form onSubmit={handlePaste} className="pt-4 border-t border-zinc-800 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <input className="input text-xs" placeholder={tab === "reddit" ? "r/forhire" : "Group name"} value={pasteForm.community} onChange={(e) => setPasteForm({ ...pasteForm, community: e.target.value })} />
              <input className="input text-xs" placeholder="Author" value={pasteForm.author} onChange={(e) => setPasteForm({ ...pasteForm, author: e.target.value })} />
              <input className="input text-xs" placeholder="Post URL (optional)" value={pasteForm.url} onChange={(e) => setPasteForm({ ...pasteForm, url: e.target.value })} />
            </div>
            <input className="input text-xs" required placeholder="Headline / summary" value={pasteForm.title} onChange={(e) => setPasteForm({ ...pasteForm, title: e.target.value })} />
            <textarea className="input text-xs min-h-[80px]" placeholder="Paste the full post text here…" value={pasteForm.body} onChange={(e) => setPasteForm({ ...pasteForm, body: e.target.value })} />
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPasteOpen(false)} className="btn-ghost text-xs">Cancel</button>
              <button type="submit" className="btn-primary text-xs">Analyze & Save Post</button>
            </div>
          </form>
        )}
      </div>

      {/* Results list */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          {["new", "routed", "dismissed", "all"].map((s) => (
            <button
              key={s}
              onClick={() => setFilterStatus(s)}
              className={`rounded-md px-3 py-1 text-xs font-medium capitalize cursor-pointer ${
                filterStatus === s ? "bg-zinc-800 text-zinc-100" : "text-zinc-500 hover:text-zinc-200"
              }`}
            >
              {s}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <button onClick={handleClassifyPending} disabled={loading} className="btn-secondary text-xs py-1 px-2.5">
            <Sparkles className="h-3.5 w-3.5 text-purple-400" /> Classify w/ Groq
          </button>
          <a href="/api/export/social" className="btn-ghost text-xs py-1 px-2 border border-zinc-800">
            <Download className="h-3.5 w-3.5" /> CSV
          </a>
          <span className="text-xs text-zinc-500 tabular-nums">{posts.length} posts</span>
        </div>
      </div>

      <div className="space-y-3">
        {posts.length === 0 ? (
          <div className="card p-10 text-center text-xs text-zinc-500">
            No posts in this view. Run a live Reddit search or paste a Facebook group post above.
          </div>
        ) : (
          posts.map((p) => (
            <div key={p.id} className="card p-4 space-y-2.5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`badge ${p.platform === "reddit" ? "bg-orange-500/15 text-orange-300 border border-orange-500/30" : "bg-blue-500/15 text-blue-300 border border-blue-500/30"}`}>
                      {p.platform}
                    </span>
                    <span className="text-xs text-zinc-400">{p.community}</span>
                    {p.author && <span className="text-xs text-zinc-600">by {p.author}</span>}
                    <StatusBadge status={p.intent_label} />
                    {p.classified_by === "groq" ? (
                      <span className="badge bg-purple-500/15 text-purple-300 border border-purple-500/30">
                        <Sparkles className="h-2.5 w-2.5" /> Groq · {p.ai_track || "verified"}
                      </span>
                    ) : (
                      <button
                        onClick={() => handleClassifyOne(p.id)}
                        className="badge bg-zinc-800/80 text-zinc-400 border border-zinc-700/70 hover:text-purple-300 cursor-pointer"
                        title="Run Groq BD classification"
                      >
                        heuristic · classify
                      </button>
                    )}
                  </div>
                  <h3 className="mt-1.5 text-sm font-semibold text-zinc-100 flex items-center gap-1.5">
                    <span>{p.title}</span>
                    {p.url && (
                      <a href={p.url} target="_blank" rel="noreferrer" className="text-zinc-500 hover:text-indigo-400">
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </h3>
                </div>
                <ScorePill score={p.intent_score} />
              </div>

              {p.body && <p className="text-xs text-zinc-400 line-clamp-3 leading-relaxed">{p.body}</p>}

              {(p.ai_reason || p.ai_suggested_pitch) && (
                <div className="rounded-lg border border-purple-500/20 bg-purple-500/5 px-3 py-2 text-xs space-y-1">
                  {p.ai_reason && (
                    <div className="text-zinc-300">
                      <span className="text-purple-300 font-medium">BD insight: </span>
                      {p.ai_reason}
                    </div>
                  )}
                  {p.ai_suggested_pitch && (
                    <div className="flex items-start justify-between gap-2 text-zinc-400">
                      <span className="italic line-clamp-2">“{p.ai_suggested_pitch}”</span>
                      <button
                        onClick={() => {
                          navigator.clipboard?.writeText(p.ai_suggested_pitch || "");
                          notify("success", "Suggested opener copied");
                        }}
                        className="btn-ghost p-1 text-purple-300 shrink-0"
                        title="Copy suggested opener"
                      >
                        <Copy className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-zinc-800/70">
                <div className="flex flex-wrap gap-1.5">
                  {(p.matched_keywords || []).map((kw) => (
                    <span key={kw} className="rounded bg-zinc-800/80 px-1.5 py-0.5 text-[10px] text-zinc-300">
                      {kw}
                    </span>
                  ))}
                </div>
                <div className="flex items-center gap-1.5">
                  {p.status === "new" ? (
                    <>
                      <button onClick={() => handleRoute(p.id, "client")} className="btn-secondary text-xs py-1 px-2.5">
                        <Building2 className="h-3.5 w-3.5 text-emerald-400" /> To Client CRM
                      </button>
                      <button onClick={() => handleRoute(p.id, "job")} className="btn-secondary text-xs py-1 px-2.5">
                        <Briefcase className="h-3.5 w-3.5 text-indigo-400" /> To Remote Jobs
                      </button>
                      <button onClick={() => handleRoute(p.id, "dismiss")} className="btn-ghost p-1.5" title="Dismiss">
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </>
                  ) : (
                    <span className="text-xs text-zinc-500 mr-1">
                      {p.routed_to ? `Routed → ${p.routed_to}` : p.status}
                    </span>
                  )}
                  <button onClick={() => handleDelete(p.id)} className="btn-ghost p-1.5 text-rose-400" title="Delete">
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
