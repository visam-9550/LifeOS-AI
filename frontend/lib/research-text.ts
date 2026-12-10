/**
 * Turns report text from the Research agent into blocks the UI can render: paragraphs and bullet lists made of plain text, **bold** and
 * citation markers like [3]. Nothing is ever rendered as HTML, so web content can't inject markup.
 */
export type Inline = { t: "text"; v: string } | { t: "bold"; v: string } | { t: "cite"; n: number };
export type Block = { type: "p"; parts: Inline[] } | { type: "ul"; items: Inline[][] };

const TOKEN = /\[(\d{1,2})\]|\*\*([^*]+)\*\*/g;
const BULLET = /^\s*(?:[-•*]|\d+[.)])\s+/;

export function parseInline(text: string): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    if (m.index! > last) out.push({ t: "text", v: text.slice(last, m.index) });
    if (m[1]) out.push({ t: "cite", n: Number(m[1]) });
    else out.push({ t: "bold", v: m[2] });
    last = m.index! + m[0].length;
  }
  if (last < text.length) out.push({ t: "text", v: text.slice(last) });
  return out;
}

export function parseBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  let para: string[] = [];
  let list: string[] = [];
  const flushPara = () => {
    if (para.length) blocks.push({ type: "p", parts: parseInline(para.join(" ")) });
    para = [];
  };
  const flushList = () => {
    if (list.length) blocks.push({ type: "ul", items: list.map(parseInline) });
    list = [];
  };
  for (const raw of text.replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.trim().replace(/^#{1,6}\s+/, "");
    if (!line) {
      flushPara();
      flushList();
    } else if (BULLET.test(line)) {
      flushPara();
      list.push(line.replace(BULLET, ""));
    } else {
      flushList();
      para.push(line);
    }
  }
  flushPara();
  flushList();
  return blocks;
}

/** Plain-text copy of a report (for the Copy button): the text with its citations, then the numbered sources. */
export function reportAsText(r: {
  title: string; summary: string; key_points: string[]; sections: { heading: string; body: string }[]; caveats: string[];
  comparison: { criteria: string[]; rows: { option: string; cells: string[] }[]; verdict: string } | null;
  sources: { n: number; title: string; url: string; cited: boolean }[];
}): string {
  const parts = [r.title, "", r.summary];
  if (r.comparison) {
    for (const row of r.comparison.rows) parts.push("", row.option, ...r.comparison.criteria.map((c, i) => `- ${c}: ${row.cells[i] ?? ""}`));
    if (r.comparison.verdict) parts.push("", "Which to choose", r.comparison.verdict);
  }
  if (r.key_points.length) parts.push("", "Key points", ...r.key_points.map((k) => `- ${k}`));
  for (const s of r.sections) parts.push("", s.heading, s.body);
  if (r.caveats.length) parts.push("", "Keep in mind", ...r.caveats.map((c) => `- ${c}`));
  const sources = r.sources.filter((s) => s.cited).length ? r.sources.filter((s) => s.cited) : r.sources;
  if (sources.length) parts.push("", "Sources", ...sources.map((s) => `[${s.n}] ${s.title} — ${s.url}`));
  return parts.join("\n").trim();
}

/** "Kindle, Kobo" / one per line / "A vs B" -> ["Kindle", "Kobo"] (no blanks, no duplicates). */
export function splitOptions(text: string): string[] {
  const seen = new Set<string>();
  return text.split(/[,;\n]|\s+(?:vs\.?|versus)\s+/i).map((s) => s.trim()).filter((s) => {
    const k = s.toLowerCase();
    if (!s || seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}

export function looksLikeUrl(text: string): boolean {
  return /^https?:\/\/\S+\.\S+/i.test(text.trim());
}
