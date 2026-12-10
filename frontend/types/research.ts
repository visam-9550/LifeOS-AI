export type ResearchDepth = "quick" | "standard" | "deep";
export type ReportKind = "research" | "comparison" | "page";

export interface ResearchStatus {
  available: boolean;
  provider: string | null;
  note: string;
}

export interface ResearchSource {
  n: number;
  url: string;
  title: string;
  domain: string;
  snippet: string;
  published: string | null;
  cited: boolean;
}

export interface ResearchSection {
  heading: string;
  body: string;
}

export interface Comparison {
  criteria: string[];
  rows: { option: string; cells: string[] }[];
  verdict: string;
}

export interface ResearchReport {
  id: string;
  kind: ReportKind;
  question: string;
  title: string;
  summary: string;
  key_points: string[];
  sections: ResearchSection[];
  comparison: Comparison | null;
  caveats: string[];
  follow_ups: string[];
  sources: ResearchSource[];
  queries: string[];
  depth: string;
  provider: string;
  searches_failed: number;
  created_at: string;
}

export interface ReportSummary {
  id: string;
  kind: ReportKind;
  title: string;
  question: string;
  summary: string;
  sources: number;
  created_at: string;
}

export interface ReportList {
  items: ReportSummary[];
  total: number;
}
