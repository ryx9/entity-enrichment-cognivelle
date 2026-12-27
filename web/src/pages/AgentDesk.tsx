import React, { useState } from "react";
import { Send, Sparkles } from "lucide-react";
import { api } from "../api";

interface ChatMsg {
  role: "user" | "assistant";
  content: string;
}

export function AgentDesk() {
  const [messages, setMessages] = useState<ChatMsg[]>([
    {
      role: "assistant",
      content:
        "I'm your Cognivelle research assistant. Ask me to prioritize today's leads, draft a cold outreach pitch for a Reddit/Facebook post, or tailor your angle for a remote job.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = input.trim();
    if (!text || loading) return;
    const next = [...messages, { role: "user" as const, content: text }];
    setMessages(next);
    setInput("");
    setLoading(true);
    try {
      const res = await api.agentChat(next);
      setMessages([...next, { role: "assistant", content: res.reply }]);
    } catch (err) {
      setMessages([...next, { role: "assistant", content: `Error: ${(err as Error).message}` }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="card flex flex-col h-[calc(100vh-140px)] max-w-4xl">
      <div className="px-5 py-3.5 border-b border-zinc-800 flex items-center gap-2 text-xs text-zinc-400">
        <Sparkles className="h-4 w-4 text-indigo-400" />
        <span>Live context injected from your unified SQLite database</span>
      </div>

      <div className="flex-1 overflow-y-auto p-5 space-y-4">
        {messages.map((m, i) => (
          <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[82%] rounded-2xl px-4 py-2.5 text-sm whitespace-pre-wrap leading-relaxed ${
                m.role === "user"
                  ? "bg-indigo-600 text-white"
                  : "bg-zinc-900 border border-zinc-800 text-zinc-200"
              }`}
            >
              {m.content}
            </div>
          </div>
        ))}
        {loading && <div className="text-xs text-zinc-500 animate-pulse">Thinking…</div>}
      </div>

      <form onSubmit={send} className="p-4 border-t border-zinc-800 flex gap-2.5">
        <input
          className="input flex-1"
          placeholder="Ask about your job leads, client pipeline, or outreach copy…"
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button type="submit" disabled={loading || !input.trim()} className="btn-primary shrink-0">
          <Send className="h-4 w-4" /> Send
        </button>
      </form>
    </div>
  );
}
