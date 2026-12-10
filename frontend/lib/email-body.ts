import type { Address } from "@/types/email";

// ---------------------------------------------------------------- cleaning (mail text is untrusted: it is only ever turned into plain text)
const INVISIBLE = /[­͏؜ᅟᅠ឴឵᠎​-‏‪-‮⁠-⁯ㅤ﻿ﾠ]/g;
const HTML_TAG = /<\s*(?:!doctype|html|head|body|div|table|tr|td|p|br|span|style|font|a|img|center|ul|li|meta|b|strong)\b[^>]*>/gi;

export function looksLikeHtml(text: string): boolean {
  return (text.slice(0, 20000).match(HTML_TAG) ?? []).length >= 3;
}

/** Text of an HTML string without ever rendering it: DOMParser builds an inert document (no scripts run, nothing loads). */
function htmlToPlain(markup: string): string {
  if (typeof DOMParser === "undefined") return markup.replace(/<(script|style|head)\b[\s\S]*?<\/\1>/gi, " ").replace(/<[^>]+>/g, " ");
  const doc = new DOMParser().parseFromString(markup, "text/html");
  doc.querySelectorAll("script,style,head,title,noscript,template,svg,iframe,object,embed,[hidden]").forEach((n) => n.remove());
  doc.querySelectorAll("a[href]").forEach((a) => {
    const href = a.getAttribute("href") ?? "";
    const text = (a.textContent ?? "").trim();
    if (/^https?:\/\//i.test(href) && text !== href) a.replaceWith(text ? `${text} (${href})` : href);
  });
  doc.querySelectorAll("br").forEach((n) => n.replaceWith("\n"));
  doc.querySelectorAll("p,div,tr,li,h1,h2,h3,h4,h5,h6,blockquote,table,ul,ol").forEach((n) => n.append("\n"));
  doc.querySelectorAll("li").forEach((n) => n.prepend("- "));
  return doc.body?.textContent ?? "";
}

/** The text to show for a message body: markup that slipped through is converted, invisible padding is removed, blank lines are collapsed. */
export function cleanBody(raw: string): string {
  let text = looksLikeHtml(raw) ? htmlToPlain(raw) : raw;
  text = text.replace(/\r\n?/g, "\n").replace(INVISIBLE, "").replace(/ /g, " ");
  const lines = text.split("\n").map((l) => (l.trimStart().startsWith(">") ? l.replace(/\s+$/, "") : l.replace(/[ \t]+/g, " ").trim()));
  return lines.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

/** Like cleanBody, for short rich text such as Google Calendar descriptions, which are HTML even with a single tag ("<p>Agenda</p>", "a<br>b"). */
export function cleanRichText(raw: string): string {
  return cleanBody(/<\/?[a-z][^>]*>/i.test(raw) ? htmlToPlain(raw) : raw);
}

// ---------------------------------------------------------------- structure: the message itself, then the quoted history Gmail folds away
export interface Block { kind: "text" | "quote"; text: string }

const ATTRIBUTION = /^(on .{8,200}wrote:|-{2,}\s*(original message|forwarded message)\s*-{2,}|from:.{3,200}|le .{8,200}a écrit\s*:)\s*$/i;

/** Splits a body into its own text and quoted blocks (lines starting with ">", with their "On … wrote:" lead-in kept inside the quote). */
export function splitBody(text: string): Block[] {
  const lines = text.split("\n");
  const blocks: Block[] = [];
  const push = (kind: Block["kind"], chunk: string[]) => {
    const joined = chunk.join("\n").replace(/^\n+|\n+$/g, "");
    if (joined.trim()) blocks.push({ kind, text: kind === "quote" ? joined.split("\n").map((l) => l.replace(/^>\s?/, "")).join("\n").trim() : joined });
  };
  let current: string[] = [];
  let mode: Block["kind"] = "text";
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const quoted = line.trimStart().startsWith(">");
    const lead = mode === "text" && !quoted && ATTRIBUTION.test(line.trim()) && lines.slice(i + 1, i + 4).some((l) => l.trimStart().startsWith(">"));
    if ((quoted || lead) && mode === "text") { push("text", current); current = []; mode = "quote"; }
    else if (!quoted && !lead && mode === "quote" && line.trim()) { push("quote", current); current = []; mode = "text"; }
    current.push(line);
  }
  push(mode, current);
  return blocks;
}

// ---------------------------------------------------------------- links
export interface Token { kind: "text" | "link"; text: string; href?: string }
const URL_RE = /https?:\/\/[^\s<>"')\]]+/gi;
const TRAILING = /[.,;:!?]+$/;

/** Splits text into plain pieces and http(s) links. Only http and https become links; the address is shown, never hidden behind other words. */
export function tokenize(text: string): Token[] {
  const out: Token[] = [];
  let last = 0;
  for (const m of text.matchAll(URL_RE)) {
    const raw = m[0].replace(TRAILING, "");
    const start = m.index ?? 0;
    if (start > last) out.push({ kind: "text", text: text.slice(last, start) });
    out.push({ kind: "link", text: raw, href: raw });
    last = start + raw.length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}

/** "example.com/path…" for display, with the full address kept in the link itself. */
export function shortUrl(href: string, max = 56): string {
  const bare = href.replace(/^https?:\/\//i, "").replace(/\/$/, "");
  return bare.length > max ? `${bare.slice(0, max - 1)}…` : bare;
}

// ---------------------------------------------------------------- people and dates (Gmail conventions)
export function senderName(a: Address | null | undefined): string {
  if (!a) return "Unknown sender";
  return a.name?.trim() || a.email.split("@")[0] || a.email;
}

export function initials(a: Address | null | undefined): string {
  if (!a) return "?";
  const name = senderName(a).replace(/[^\p{L}\p{N} ]/gu, " ").trim();
  const parts = name.split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  return ((parts[0][0] ?? "") + (parts.length > 1 ? (parts[parts.length - 1][0] ?? "") : "")).toUpperCase();
}

/** A stable hue (0-359) per sender so the same person always gets the same avatar colour. */
export function avatarHue(seed: string): number {
  let h = 0;
  for (let i = 0; i < seed.length; i++) h = (h * 31 + seed.charCodeAt(i)) >>> 0;
  return h % 360;
}

/** Gmail's list dates: the time today, "Nov 24" this year, "11/24/25" before that. */
export function listDate(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (d.getFullYear() === now.getFullYear()) return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return d.toLocaleDateString(undefined, { year: "2-digit", month: "numeric", day: "numeric" });
}

/** Gmail's message header date: "Nov 24, 2026, 9:36 PM (2 days ago)". */
export function fullDate(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const text = d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  const days = Math.floor((now.getTime() - d.getTime()) / 86_400_000);
  const ago = days <= 0 ? "" : days === 1 ? " (1 day ago)" : days < 60 ? ` (${days} days ago)` : "";
  return text + ago;
}

/** A one-line preview of a body for collapsed messages. */
export function preview(body: string, max = 140): string {
  const one = cleanBody(body).replace(/^>.*$/gm, "").replace(/\s+/g, " ").trim();
  return one.length > max ? `${one.slice(0, max - 1)}…` : one;
}
