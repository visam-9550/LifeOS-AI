import type { Citation } from "@/types/learning-mentor";

export type Block = { type: "text"; text: string } | { type: "code"; lang: string; code: string };
export type Piece = { type: "text"; text: string } | { type: "cite"; n: number; label: string };

/** Splits model text into prose and fenced code blocks. An unclosed fence is treated as code to the end of the text. */
export function splitFences(input: string): Block[] {
  const blocks: Block[] = [];
  const re = /```([^\n`]*)\n?([\s\S]*?)(?:```|$)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(input)) !== null) {
    if (m.index === re.lastIndex) re.lastIndex++;
    if (m.index > last) blocks.push({ type: "text", text: input.slice(last, m.index) });
    blocks.push({ type: "code", lang: m[1].trim(), code: m[2].replace(/\n$/, "") });
    last = m.index + m[0].length;
  }
  if (last < input.length) blocks.push({ type: "text", text: input.slice(last) });
  return blocks.filter((b) => (b.type === "code" ? true : b.text.length > 0));
}

/** Turns `[n]` markers into citation pieces ONLY when `n` is in `valid`; any other marker stays plain text. */
export function splitMarkers(text: string, valid: ReadonlySet<number>): Piece[] {
  const pieces: Piece[] = [];
  const re = /\[(\d{1,2})\]/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    const n = Number(m[1]);
    if (!valid.has(n)) continue;
    if (m.index > last) pieces.push({ type: "text", text: text.slice(last, m.index) });
    pieces.push({ type: "cite", n, label: m[0] });
    last = m.index + m[0].length;
  }
  if (last < text.length) pieces.push({ type: "text", text: text.slice(last) });
  return pieces;
}

/** Keeps only well-formed citations (finite numeric `n`, text title) from a loosely typed server payload. */
export function cleanCitations(raw: unknown): Citation[] {
  if (!Array.isArray(raw)) return [];
  const out: Citation[] = [];
  for (const c of raw) {
    if (!c || typeof c !== "object") continue;
    const r = c as Record<string, unknown>;
    if (typeof r.n !== "number" || !Number.isFinite(r.n)) continue;
    out.push({ n: r.n, title: typeof r.title === "string" ? r.title : "Document", section: typeof r.section === "string" ? r.section : null, snippet: typeof r.snippet === "string" ? r.snippet : "" });
  }
  return out;
}

/** Valid marker numbers for one message. */
export function citationSet(citations: Citation[]): Set<number> {
  return new Set(citations.map((c) => c.n));
}

export function modeLabel(mode: string, hints?: number): string {
  if (mode === "hint") return hints ? `Hint ${hints} of 2` : "Hint";
  if (mode === "solution") return "Full solution";
  return "Explanation";
}

export const ALLOWED_DOC_EXTENSIONS = [".txt", ".md", ".markdown", ".rst", ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".c", ".cpp", ".h", ".cs", ".rb", ".php", ".sql", ".json", ".yaml", ".yml", ".toml", ".html", ".css", ".sh"];
export const MAX_DOC_BYTES = 2 * 1024 * 1024;

/** Client-side pre-check; the server re-validates. PDF is explicitly unsupported. */
export function checkDocumentUpload(file: { name: string; size: number }): string | null {
  const name = file.name.toLowerCase();
  if (name.endsWith(".pdf")) return "PDF is not supported yet. Export it as text or Markdown and upload that.";
  if (!ALLOWED_DOC_EXTENSIONS.some((e) => name.endsWith(e))) return "Only text, Markdown and source-code files are supported.";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_DOC_BYTES) return "That file is over 2 MB. Split it and upload the parts.";
  return null;
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function titleCase(s: string): string {
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}
