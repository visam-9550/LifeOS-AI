// Mirrors backend/app/schemas/{learning,learning_profile,learning_assessment,learning_roadmap}.py (Module 4, PART A).

export type Level = "beginner" | "intermediate" | "advanced";
export type Priority = "low" | "medium" | "high";
export type GoalStatus = "active" | "completed" | "archived";

// ---------------------------------------------------------------- profile
export interface LevelHistoryEntry { at: string; level: string; evidence_count?: number; confidence?: string }
export interface SkillItem {
  name: string;
  self_reported_level: string | null;
  verified_level: string | null;
  verified: boolean;
  evidence_count: number;
  last_assessed_at: string | null;
  level_history: LevelHistoryEntry[];
}
export interface CourseItem { id: string; title: string; completed_on: string | null }
export interface ProjectItem { id: string; name: string; description: string | null; technologies: string[] }
export interface HistoryItem { at: string; kind: string; detail: string }
export interface KnowledgeGap { skill: string; topic: string; score: number; evidence: number; skill_key?: string; updated_at?: string }
export interface Preferences { learning_style?: string | null; preferred_formats?: string[] | null; hours_per_week?: number | null; notes?: string | null }
export interface Profile {
  id: string;
  experience_level: Level | null;
  target_roles: string[];
  preferences: Preferences;
  skills: SkillItem[];
  courses: CourseItem[];
  projects: ProjectItem[];
  history: HistoryItem[];
  verified_skills: number;
  knowledge_gaps: KnowledgeGap[];
  note: string;
  created_at: string;
  updated_at: string;
}
export interface SkillIn { name: string; level?: Level | null }
export interface CourseIn { title: string; completed_on?: string | null }
export interface ProjectIn { name: string; description?: string | null; technologies?: string[] }
export interface PreferencesIn { learning_style?: string | null; preferred_formats?: string[] | null; hours_per_week?: number | null; notes?: string | null }
export interface ProfileCreate {
  experience_level?: Level | null;
  target_roles?: string[];
  preferences?: PreferencesIn | null;
  skills?: SkillIn[];
  courses?: CourseIn[];
  projects?: ProjectIn[];
}
export interface ProfilePatch {
  experience_level?: Level | null;
  clear_experience_level?: boolean;
  target_roles?: string[];
  preferences?: PreferencesIn | null;
  skills?: SkillIn[];
  remove_skills?: string[];
  add_courses?: CourseIn[];
  remove_courses?: string[];
  add_projects?: ProjectIn[];
  remove_projects?: string[];
}

// ---------------------------------------------------------------- goals
export interface Goal {
  id: string;
  topic: string;
  level: Level | null;
  target_date: string | null;
  hours_per_week: number | null;
  status: GoalStatus;
  has_roadmap: boolean;
  has_study_plan: boolean;
  target_role: string | null;
  skills: string[];
  priority: Priority | null;
}
export interface GoalInput { topic: string; level?: Level | null; target_date?: string | null; hours_per_week?: number | null; target_role?: string | null; skills?: string[]; priority?: Priority | null }
export interface GoalPatch extends Partial<GoalInput> { clear_target_date?: boolean; status?: GoalStatus }

// ---------------------------------------------------------------- assessments
export type QuestionType = "mcq" | "conceptual" | "coding" | "practical";
export interface AssessmentCreate { skill: string; level: Level; count: number; types: QuestionType[]; topics?: string | null }
export interface QuestionView {
  id: string;
  type: QuestionType | string;
  topic: string;
  text: string;
  options: { key: string; text: string }[];
  difficulty: string;
  notice: string | null;
}
export interface Assessment { id: string; skill: string; level: string; status: string; questions: QuestionView[]; created_at: string; note: string }
export interface AssessmentListItem { id: string; skill: string; level: string; status: string; questions: number; created_at: string; verified_level: string | null }
export interface AnswerIn { question_id: string; response: string }
export interface ResultItem {
  question_id: string;
  type: string;
  topic: string;
  difficulty: string;
  question: string;
  your_answer: string;
  correct_answer: string | null;
  score: number;
  method: string;
  explanation: string;
  missed_criteria: string[];
  executed: boolean;
}
export interface Proficiency {
  skill: string;
  verified_level: string | null;
  reason: string;
  confidence: string;
  evidence_count: number;
  assessments: number;
  band_scores: Record<string, number | null>;
  previous_level: string | null;
  message: string;
}
export interface GapItem { topic: string; score: number; evidence: number; weak_signal: boolean }
export interface AssessmentResults {
  assessment_id: string;
  skill: string;
  score_percent: number;
  answered: number;
  skipped: number;
  results: ResultItem[];
  proficiency: Proficiency;
  gaps: GapItem[];
  note: string;
  submitted_at: string;
}

// ---------------------------------------------------------------- roadmaps and lessons
export interface LessonRef { id: string; title: string; estimated_minutes: number; concepts: string[]; completed: boolean; skipped: boolean }
export interface RoadmapModule {
  id: string;
  title: string;
  objectives: string[];
  prerequisites: string[];
  lessons: LessonRef[];
  exercises: string[];
  project: string;
  completion_criteria: string[];
  completed: boolean;
}
export interface RoadmapPhase { id: string; title: string; modules: RoadmapModule[] }
export type GapStatus = "met" | "met_self_reported" | "gap";
export interface GapRow {
  skill: string;
  target_level: string;
  current_level: string | null;
  source: "verified" | "self_reported" | "none" | string;
  status: GapStatus;
  steps_to_target: number;
}
export interface Schedule {
  total_hours: number;
  weekly_hours: number | null;
  weeks_needed: number | null;
  weeks_available: number | null;
  fits_target: boolean | null;
  note: string;
}
export interface RoadmapProgress { lessons_total: number; lessons_done: number; lessons_skipped: number; modules_done: number; modules_total: number; percent: number }
export interface Roadmap {
  id: string;
  goal_id: string;
  topic: string;
  version: number;
  status: string;
  level: string;
  summary: string;
  required_skills: { name: string; target_level: string }[];
  gap_analysis: GapRow[];
  phases: RoadmapPhase[];
  schedule: Schedule;
  progress: RoadmapProgress;
  notes: string;
  supersedes: string | null;
  origin: string;
  created_at: string;
  note: string;
}
export interface RoadmapListItem { id: string; goal_id: string; topic: string; version: number; status: string; level: string; percent: number; created_at?: string }
export interface RoadmapPatch { notes?: string; archived?: boolean; skip_lessons?: string[]; unskip_lessons?: string[] }
export interface CodeExample { title?: string; language?: string; code?: string; explanation?: string }
export interface KnowledgeCheckQuestion { number: number; question: string; options: { key: string; text: string }[] }
export interface Lesson {
  id: string;
  title: string;
  module: string;
  roadmap_id: string;
  objective: string;
  explanation: string;
  why_it_matters: string;
  use_case: string;
  workflow: string;
  steps: string[];
  code_examples: CodeExample[];
  expected_output: string;
  common_errors: string[];
  debugging_exercise: string;
  assignment: string;
  knowledge_check: KnowledgeCheckQuestion[];
  completion_criteria: string[];
  completed: boolean;
  origin: string;
  note: string;
}
export interface CheckResult { number: number; your_answer: string; correct_answer: string; correct: boolean; explanation: string }
export interface LessonComplete {
  lesson_id: string;
  title: string;
  already_completed: boolean;
  check_percent: number | null;
  verified_by_check: boolean;
  check_results: CheckResult[];
  roadmap_percent: number;
  message: string;
}

// ---------------------------------------------------------------- overview and recommendation
export interface OverviewGoal { id: string; topic: string; level: string | null; priority: string | null; target_role: string | null }
export interface OverviewRoadmap { id: string; goal_id?: string; topic: string; version: number; status: string; level: string; percent: number }
export interface RecentActivity { kind: string; at: string; title: string | null }
export interface Overview {
  streak_days: number;
  active_days_last_30: number;
  goals: OverviewGoal[];
  roadmaps: OverviewRoadmap[];
  assessments_taken: number;
  verified_skills: number;
  self_reported_skills: number;
  knowledge_gaps: KnowledgeGap[];
  hours_logged: number;
  recent: RecentActivity[];
  note: string;
}
export interface Recommendation {
  action: string;
  rule: string;
  reason: string;
  confidence: string;
  evidence: Record<string, unknown>;
  roadmap_id: string | null;
  next_lesson: { id: string; title: string; module?: string } | null;
  exercise: string | null;
  topics: string[];
  prerequisite: string | null;
  note: string;
}
