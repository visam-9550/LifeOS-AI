import { apiJson } from "@/services/api-client";
import type { ReportList, ResearchDepth, ResearchReport, ResearchStatus } from "@/types/research";

const R = "/research";

export function getResearchStatus(signal?: AbortSignal): Promise<ResearchStatus> {
  return apiJson<ResearchStatus>(`${R}/status`, { signal });
}
/** Searches the web live and writes a cited report (saved to history). Takes ~10 s (quick) to a minute or more (deep). */
export function runResearch(question: string, depth: ResearchDepth, recencyDays?: number): Promise<ResearchReport> {
  return apiJson<ResearchReport>(R, { method: "POST", body: { question, depth, recency_days: recencyDays ?? null } });
}
export function compareOptions(options: string[], criteria: string[], context?: string): Promise<ResearchReport> {
  return apiJson<ResearchReport>(`${R}/compare`, { method: "POST", body: { options, criteria, context: context || null } });
}
export function readPage(url: string, question?: string): Promise<ResearchReport> {
  return apiJson<ResearchReport>(`${R}/read`, { method: "POST", body: { url, question: question || null } });
}
export function listReports(q?: string, signal?: AbortSignal): Promise<ReportList> {
  return apiJson<ReportList>(`${R}/reports`, { query: { q: q || undefined, limit: 50 }, signal });
}
export function getReport(id: string, signal?: AbortSignal): Promise<ResearchReport> {
  return apiJson<ResearchReport>(`${R}/reports/${encodeURIComponent(id)}`, { signal });
}
export function deleteReport(id: string): Promise<void> {
  return apiJson<void>(`${R}/reports/${encodeURIComponent(id)}`, { method: "DELETE" });
}
