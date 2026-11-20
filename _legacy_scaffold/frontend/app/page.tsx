"use client";

import { FormEvent, useEffect, useState } from "react";
import { Plus, Send, Sparkles } from "lucide-react";

type Conversation = { id: string; title: string };
type Message = { role: "user" | "assistant"; content: string; intent?: string; intent_reason?: string; target_agents?: string[] };
type AssistantResponse = Message & { conversation_id: string; message_id: string; response: string; primary_intent: string; intents: string[]; target_agents: string[]; intent_reason: string; execution_status: string };

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, { ...init, credentials: "include", headers: { "Content-Type": "application/json", ...init?.headers } });
  if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail?.message ?? "Request failed"); }
  return response.status === 204 ? (undefined as T) : response.json();
}

export default function Home() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { request<Conversation[]>("/conversations").then(setConversations).catch(() => undefined); }, []);

  const newChat = () => { setConversationId(undefined); setMessages([]); setError(""); };
  const send = async (event: FormEvent | KeyboardEvent) => {
    event.preventDefault();
    const content = input.trim();
    if (!content || loading) return;
    setInput(""); setError(""); setMessages((current) => [...current, { role: "user", content }]); setLoading(true);
    try {
      const result = await request<AssistantResponse>("/assistant/chat", { method: "POST", body: JSON.stringify({ conversation_id: conversationId, content }) });
      setConversationId(result.conversation_id);
      setMessages((current) => [...current, { role: "assistant", content: result.response, intent: result.primary_intent, intent_reason: result.intent_reason, target_agents: result.target_agents }]);
      setConversations((current) => current.some((item) => item.id === result.conversation_id) ? current : [{ id: result.conversation_id, title: content.slice(0, 60) }, ...current]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to send message."); } finally { setLoading(false); }
  };

  return <div className="shell">
    <aside className="sidebar"><div className="brand"><Sparkles size={18} /> LifeOS <span>AI</span></div><button className="new-chat" onClick={newChat}><Plus size={16} /> New chat</button><div className="history">{conversations.map((item) => <button key={item.id} className={conversationId === item.id ? "active" : ""} onClick={async () => { setConversationId(item.id); setMessages(await request<Message[]>(`/conversations/${item.id}/messages`)); }}>{item.title}</button>)}</div><div className="user-box">Your private AI workspace</div></aside>
    <main className="main"><section className="hero"><h1>What can I help you with?</h1><p>LifeOS AI brings your plans, learning, finances, and everyday tasks into one thoughtful conversation.</p></section><section className="messages">{messages.map((message, index) => <article className={`message ${message.role}`} key={`${index}-${message.content}`}>{message.content}{message.role === "assistant" && message.intent && <details className="analysis"><summary>AI analysis</summary><p><strong>Intent:</strong> {message.intent}</p><p><strong>Agents:</strong> {message.target_agents?.join(", ")}</p><p><strong>Why this intent?</strong> {message.intent_reason}</p></details>}</article>)}{loading && <article className="message assistant">Thinking...</article>}</section>{error && <div className="error">{error}</div>}<form className="composer" onSubmit={send}><textarea value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(event); } }} placeholder="Ask LifeOS AI anything..." aria-label="Message" /><button className="send" disabled={loading || !input.trim()} aria-label="Send"><Send size={18} /></button></form></main>
  </div>;
}
