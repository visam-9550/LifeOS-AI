import type { GapStatus, KnowledgeGap } from "@/types/learning";

export const LEVELS = ["beginner", "intermediate", "advanced"] as const;

/** Builds a `/learning?tab=...` URL (the workspace shell reads `?tab=`; Overview is the bare path). */
export function learningHref(tab: string, params: Record<string, string | null | undefined> = {}): string {
  const q = new URLSearchParams();
  if (tab !== "overview") q.set("tab", tab);
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
  const s = q.toString();
  return s ? `/learning?${s}` : "/learning";
}

/** "2026-11-05T10:30:00Z" -> local "5 Nov 2026, 16:00"; empty for missing or invalid input. */
export function dateTimeLabel(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function levelLabel(level: string | null | undefined): string {
  return level ? level.charAt(0).toUpperCase() + level.slice(1) : "";
}

/** Gap-analysis row status as text. `met_self_reported` is never shown as "met": it is claimed, not verified. */
export function gapStatusLabel(status: GapStatus | string): string {
  if (status === "met") return "Met (verified)";
  if (status === "met_self_reported") return "Claimed, not verified";
  if (status === "gap") return "Gap";
  return status;
}

/** Splits comma/semicolon/newline separated text into trimmed, de-duplicated (case-insensitive) items. */
export function splitList(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of text.split(/[,;\n]/)) {
    const item = part.trim().replace(/\s+/g, " ");
    if (item && !seen.has(item.toLowerCase())) {
      seen.add(item.toLowerCase());
      out.push(item);
    }
  }
  return out;
}

/** Knowledge-gap score is 0-1 mastery; the server's number is shown as a rounded percent, not recomputed. */
export function gapPercent(score: number): number {
  return Math.round(Math.max(0, Math.min(1, score)) * 100);
}

/** A gap backed by fewer than two pieces of evidence is a weak signal (server rule). */
export function isWeakSignal(gap: Pick<KnowledgeGap, "evidence">): boolean {
  return gap.evidence < 2;
}

/** Lowest score first: the weakest topics are the ones worth acting on. */
export function rankGaps<T extends { score: number }>(gaps: T[]): T[] {
  return [...gaps].sort((a, b) => a.score - b.score);
}

/** "<roadmapId>:<lessonId>" -> roadmap id (everything before the first colon). */
export function roadmapOfLesson(lessonId: string): string {
  const i = lessonId.indexOf(":");
  return i > 0 ? lessonId.slice(0, i) : "";
}

/** Maps answers {questionNumber: letter} to the body the API expects, dropping blanks. */
export function cleanAnswers(answers: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(answers).filter(([, v]) => v.trim()));
}

/** "completed_on"-style event kinds ("lesson_completed") as readable text. */
export function activityLabel(kind: string): string {
  const text = kind.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Evaluation method as text: fixed-rule results are "exact"; free-text answers are graded by a model against a rubric and count for less. */
export function methodLabel(method: string): string {
  if (method === "exact") return "Exact match";
  if (method === "llm_rubric" || method.includes("rubric") || method.includes("llm")) return "Model-graded rubric";
  return method;
}

/** 0-1 score as a whole percent (the server's number, only rounded for display). */
export function scorePercent(score: number): number {
  return Math.round(Math.max(0, Math.min(1, score)) * 100);
}
