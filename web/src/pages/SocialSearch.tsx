import React, { useCallback, useEffect, useState } from "react";
import { Search, ExternalLink, Building2, Briefcase, X, Plus } from "lucide-react";
import { api } from "../api";
import type { SocialPost } from "../types";
import { ScorePill, StatusBadge } from "../components/Badges";

export function SocialSearch({
  notify,
  onStatsChange,
}: {
  notify: (kind: "success" | "error" | "info", text: string) => void;
  onStatsChange: () => void;
}) {
  const [platform, setPlatform] = useState<"reddit" | "facebook">("reddit");
  const [subreddits, setSubreddits] = useState("forhire, remotejs, remotepython, SaaS, Entrepreneur, AI_Agents");
  const [keywords, setKeywords] = useState("hiring, looking for, developer, website, ai, automation, react, fastapi");
  const [redditQuery, setRedditQuery] = useState("");
  const [fbQuery, setFbQuery] = useState('site:facebook.com/groups "looking for a developer" OR "need a website"');
  const [loading, setLoading] = useState(false);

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

  const handlePaste = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.importSocialPost({ platform, ...pasteForm });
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

  return (
    <div className="space-y-5">
      {/* Search Console */}
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-1 rounded-lg bg-zinc-950 border border-zinc-800 p-1">
            <button
              onClick={() => setPlatform("reddit")}
              className={`rounded-md px-3.5 py-1.5 text-xs font-medium cursor-pointer ${
                platform === "reddit" ? "bg-orange-500/20 text-orange-300 border border-orange-500/30" : "text-zinc-400 hover:text-zinc-100"
              }`}
            >
              Reddit Live Search
            </button>
            <button
              onClick={() => setPlatform("facebook")}
              className={`rounded-md px-3.5 py-1.5 text-xs font-medium cursor-pointer ${
                platform === "facebook" ? "bg-blue-500/20 text-blue-300 border border-blue-500/30" : "text-zinc-400 hover:text-zinc-100"
              }`}
            >
              Facebook Search
            </button>
          </div>
          <button onClick={() => setPasteOpen((v) => !v)} className="btn-secondary text-xs">
            <Plus className="h-3.5 w-3.5" /> Paste Post Manually
          </button>
        </div>

        {platform === "reddit" ? (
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
        ) : (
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
              Uses your Exa / Firecrawl / Tavily router key from <code className="text-zinc-400">mcp/.env</code>. No API key? Click <strong className="text-zinc-300">Paste Post Manually</strong> to analyze & route any FB group post right away.
            </p>
          </form>
        )}

        {pasteOpen && (
          <form onSubmit={handlePaste} className="pt-4 border-t border-zinc-800 space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <input className="input text-xs" placeholder={platform === "reddit" ? "r/forhire" : "Group name"} value={pasteForm.community} onChange={(e) => setPasteForm({ ...pasteForm, community: e.target.value })} />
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
      <div className="flex items-center justify-between">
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
        <span className="text-xs text-zinc-500 tabular-nums">{posts.length} posts</span>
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

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-zinc-800/70">
                <div className="flex flex-wrap gap-1.5">
                  {(p.matched_keywords || []).map((kw) => (
                    <span key={kw} className="rounded bg-zinc-800/80 px-1.5 py-0.5 text-[10px] text-zinc-300">
                      {kw}
                    </span>
                  ))}
                </div>
                {p.status === "new" ? (
                  <div className="flex items-center gap-1.5">
                    <button onClick={() => handleRoute(p.id, "client")} className="btn-secondary text-xs py-1 px-2.5">
                      <Building2 className="h-3.5 w-3.5 text-emerald-400" /> To Client CRM
                    </button>
                    <button onClick={() => handleRoute(p.id, "job")} className="btn-secondary text-xs py-1 px-2.5">
                      <Briefcase className="h-3.5 w-3.5 text-indigo-400" /> To Remote Jobs
                    </button>
                    <button onClick={() => handleRoute(p.id, "dismiss")} className="btn-ghost p-1.5" title="Dismiss">
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : (
                  <span className="text-xs text-zinc-500">
                    {p.routed_to ? `Routed → ${p.routed_to}` : p.status}
                  </span>
                )}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
