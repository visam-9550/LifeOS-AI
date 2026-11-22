// Mirrors backend/app/schemas/learning_rag.py, learning_coding.py and learning_career.py (docs/module4-api.md).

// ---------------------------------------------------------------- documents and tutor
export type DocumentStatus = "processing" | "indexed" | "failed";

export interface LearningDocument {
  id: string;
  title: string;
  filename: string;
  size_bytes: number;
  status: DocumentStatus;
  chunk_count: number;
  suspicious_chunks: number;
  embedding_model: string | null;
  chunking: Record<string, number>;
  needs_reindex: boolean;
  error: string | null;
  created_at: string;
  updated_at: string;
}
export interface DocumentList { items: LearningDocument[]; note: string }

export interface SearchHit {
  n: number;
  chunk_id: string;
  document_id: string;
  title: string;
  section: string | null;
  text: string;
  score: number;
  vector_score: number;
  lexical_score: number;
}
export interface SearchResult {
  hits: SearchHit[];
  excluded_suspicious: number;
  indexed_documents: number;
  stale_documents: number;
  note: string;
}

export type TutorMode = "explain" | "hint" | "solution";
export interface Citation {
  n: number;
  title: string;
  section?: string | null;
  snippet: string;
  document_id?: string;
  chunk_id?: string;
}
export interface TutorInput {
  message: string;
  session_id?: string;
  lesson_id?: string;
  use_documents: boolean;
  document_ids?: string[];
}
export interface TutorReply {
  session_id: string;
  turn: number;
  mode: TutorMode;
  answer: string;
  citations: Citation[];
  used_documents: boolean;
  excluded_suspicious: number;
  note: string;
}
/** Stored session message (the server returns plain dicts). */
export interface TutorMessage {
  role: "user" | "assistant";
  content: string;
  at?: string;
  mode?: TutorMode;
  citations?: Citation[];
}
export interface TutorSession { id: string; lesson_id: string | null; messages: TutorMessage[]; hints: Record<string, number>; created_at: string }
export interface TutorSessionSummary { id: string; lesson_id: string | null; turns: number; updated_at: string; preview: string }

// ---------------------------------------------------------------- coding mentor and projects
export type Severity = "info" | "warning" | "error";
export interface ReviewScore { category: string; score: number; reason: string }
export interface Finding { category: string; severity: Severity; line: number | null; message: string; suggestion: string }
export interface CodeReview {
  id: string;
  language: string;
  summary: string;
  scores: ReviewScore[];
  overall: number | null;
  findings: Finding[];
  complexity: { time?: string; space?: string; notes?: string };
  suggested_tests: { name: string; input: string; expected: string }[];
  hints: string[];
  refactoring: string[];
  executed: boolean;
  execution: Record<string, unknown> | null;
  note: string;
  created_at: string;
}
export interface CodeReviewInput { code: string; language?: string; task?: string; focus?: string }
export interface CodeReviewSummary { id: string; language: string; overall: number | null; summary: string; executed: boolean; created_at: string }

export type MilestoneStatus = "todo" | "in_progress" | "done";
export interface Milestone { id: string; title: string; tasks: string[]; deliverable: string; status: MilestoneStatus; notes: string; reviews: number }
export interface Project {
  id: string;
  title: string;
  level: string;
  topic: string;
  problem_statement: string;
  learning_outcomes: string[];
  prerequisites: string[];
  tech_stack: string[];
  requirements: string[];
  architecture: string;
  milestones: Milestone[];
  code_examples: { title?: string; language?: string; code?: string; explanation?: string }[];
  testing: string;
  deployment: string;
  evaluation_criteria: string[];
  progress_percent: number;
  milestones_done: number;
  created_at: string;
  origin: string;
  note: string;
}
export type Level = "beginner" | "intermediate" | "advanced";
export interface ReviewLine { text: string; quote: string; quote_verified: boolean }
export interface MilestoneReview {
  milestone_id: string;
  done_well: ReviewLine[];
  missing: ReviewLine[];
  bugs: ReviewLine[];
  next_steps: string[];
  executed: boolean;
  note: string;
}

// ---------------------------------------------------------------- career
export interface RoleRequirement { name: string; level: string; weight: number; aliases?: string[] }
export interface Role { name: string; custom: boolean; requirements: RoleRequirement[] }
export type RequirementStatus = "verified_meets" | "self_reported_meets" | "below_verified" | "below_self_reported" | "missing";
export interface AlignmentRow {
  requirement: string;
  needed_level: string;
  your_level: string | null;
  source: string | null;
  matched_skill: string | null;
  status: RequirementStatus;
  weight: number;
  steps_to_target: number;
}
export interface Alignment {
  role: string;
  alignment_percent: number;
  verified_percent: number;
  met: number;
  total: number;
  requirements: AlignmentRow[];
  changed_since_last: number | null;
  disclaimer: string;
  computed_at: string;
}
export interface CareerStep { requirement: string; action: "learn" | "verify"; from_level: string | null; to_level: string; why: string; priority: number }
export interface AlignmentSnapshot { at: string; role: string; alignment_percent: number; verified_percent: number }
export interface CareerRoadmap { role: string; alignment_percent: number; steps: CareerStep[]; history: AlignmentSnapshot[]; disclaimer: string }
export interface CreatedGoal { id: string; topic: string; level: string; target_role: string }
export interface ResumePoint { point: string; quote: string; suggestion: string }
export interface ResumeReview {
  role: string;
  summary: string;
  strengths: ResumePoint[];
  weaknesses: ResumePoint[];
  suggestions: string[];
  missing_for_role: string[];
  alignment_percent: number;
  dropped_unsupported: number;
  note: string;
}
export type SkillMatch = "verified" | "self_reported" | "missing";
export interface JobSkill { skill: string; status: SkillMatch; level: string | null }
export interface JobAnalysis {
  title: string;
  seniority: string;
  required: JobSkill[];
  preferred: JobSkill[];
  responsibilities: string[];
  coverage_percent: number;
  role_alignment_percent: number | null;
  note: string;
}

export type InterviewKind = "technical" | "behavioral" | "coding";
export interface InterviewQuestion { id: string; text: string; topic: string; follow_up_of: string | null; strong_answer_covers?: string[] }
export interface InterviewDimension { dimension: string; score: number; reason: string; evidence_quote: string; quote_verified: boolean }
export interface EvalPoint { point: string; quote?: string }
export interface InterviewAnswer {
  question_id: string;
  answer?: string;
  dimensions: InterviewDimension[];
  overall_percent: number;
  strengths: EvalPoint[];
  improvements: EvalPoint[];
}
export interface AnswerEvaluation {
  question_id: string;
  dimensions: InterviewDimension[];
  overall_percent: number;
  strengths: EvalPoint[];
  improvements: EvalPoint[];
  follow_up: { id: string; text: string } | null;
  note: string;
}
export interface InterviewSummary {
  overall_percent: number;
  dimension_averages: Record<string, number>;
  weakest_dimension: string | null;
  answered: number;
  questions: number;
  unanswered: number;
  note: string;
}
export interface Interview {
  id: string;
  role: string;
  level: string;
  kind: InterviewKind;
  status: string;
  questions: InterviewQuestion[];
  answers: InterviewAnswer[];
  summary: InterviewSummary | null;
  created_at: string;
}
export interface InterviewListItem { id: string; role: string; level: string; kind: string; status: string; answered: number; overall_percent: number | null; created_at: string }
