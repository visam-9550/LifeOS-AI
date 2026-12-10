import { apiJson } from "@/services/api-client";
import type {
  Alignment, AnswerEvaluation, CareerRoadmap, CodeReview, CodeReviewInput, CodeReviewSummary, CreatedGoal, DocumentList, Interview,
  InterviewKind, InterviewListItem, Level, LearningDocument, MilestoneReview, MilestoneStatus, Project, ResumeReview, Role,
  RoleRequirement, JobAnalysis, SearchResult, TutorInput, TutorReply, TutorSession, TutorSessionSummary,
} from "@/types/learning-mentor";

const enc = encodeURIComponent;
const L = "/learning";

// ---------------------------------------------------------------- documents
export function listDocuments(signal?: AbortSignal): Promise<DocumentList> {
  return apiJson<DocumentList>(`${L}/documents`, { signal });
}
export function uploadDocument(file: File, title?: string): Promise<LearningDocument> {
  const body = new FormData();
  body.set("file", file);
  if (title?.trim()) body.set("title", title.trim());
  return apiJson<LearningDocument>(`${L}/documents`, { method: "POST", body });
}
export function deleteDocument(id: string): Promise<void> {
  return apiJson<void>(`${L}/documents/${enc(id)}`, { method: "DELETE" });
}
export function reindexDocument(id: string): Promise<LearningDocument> {
  return apiJson<LearningDocument>(`${L}/documents/${enc(id)}/reindex`, { method: "POST" });
}
export function searchDocuments(query: string, documentIds?: string[], k?: number): Promise<SearchResult> {
  return apiJson<SearchResult>(`${L}/documents/search`, { method: "POST", body: { query, ...(k ? { k } : {}), ...(documentIds?.length ? { document_ids: documentIds } : {}) } });
}

// ---------------------------------------------------------------- tutor
export function askTutor(body: TutorInput): Promise<TutorReply> {
  return apiJson<TutorReply>(`${L}/tutor`, { method: "POST", body });
}
export function listTutorSessions(signal?: AbortSignal): Promise<{ items: TutorSessionSummary[] }> {
  return apiJson(`${L}/tutor/sessions`, { signal });
}
export function getTutorSession(id: string, signal?: AbortSignal): Promise<TutorSession> {
  return apiJson<TutorSession>(`${L}/tutor/sessions/${enc(id)}`, { signal });
}

// ---------------------------------------------------------------- coding mentor
export function reviewCode(body: CodeReviewInput): Promise<CodeReview> {
  return apiJson<CodeReview>(`${L}/code-review`, { method: "POST", body });
}
export function listCodeReviews(signal?: AbortSignal): Promise<{ items: CodeReviewSummary[] }> {
  return apiJson(`${L}/code-review`, { signal });
}
export function getCodeReview(id: string, signal?: AbortSignal): Promise<CodeReview> {
  return apiJson<CodeReview>(`${L}/code-review/${enc(id)}`, { signal });
}

// ---------------------------------------------------------------- projects
export function createProject(body: { topic: string; level: Level; goal?: string }): Promise<Project> {
  return apiJson<Project>(`${L}/projects`, { method: "POST", body });
}
export function listProjects(signal?: AbortSignal): Promise<{ items: Project[] }> {
  return apiJson(`${L}/projects`, { signal });
}
export function getProject(id: string, signal?: AbortSignal): Promise<Project> {
  return apiJson<Project>(`${L}/projects/${enc(id)}`, { signal });
}
export function patchMilestone(projectId: string, milestoneId: string, patch: { status?: MilestoneStatus; notes?: string }): Promise<Project> {
  return apiJson<Project>(`${L}/projects/${enc(projectId)}/milestones/${enc(milestoneId)}`, { method: "PATCH", body: patch });
}
export function reviewMilestone(projectId: string, milestoneId: string, body: { submission: string; code?: string }): Promise<MilestoneReview> {
  return apiJson<MilestoneReview>(`${L}/projects/${enc(projectId)}/milestones/${enc(milestoneId)}/review`, { method: "POST", body });
}

// ---------------------------------------------------------------- career
export function listRoles(signal?: AbortSignal): Promise<Role[]> {
  return apiJson<Role[]>(`${L}/career/roles`, { signal });
}
export function saveCustomRole(body: { name: string; requirements: RoleRequirement[] }): Promise<Role[]> {
  return apiJson<Role[]>(`${L}/career/roles/custom`, { method: "PUT", body });
}
export function deleteCustomRole(name: string): Promise<void> {
  return apiJson<void>(`${L}/career/roles/custom/${enc(name)}`, { method: "DELETE" });
}
export function getAlignment(role: string, signal?: AbortSignal): Promise<Alignment> {
  return apiJson<Alignment>(`${L}/career/alignment`, { query: { role }, signal });
}
export function getCareerRoadmap(role: string, signal?: AbortSignal): Promise<CareerRoadmap> {
  return apiJson<CareerRoadmap>(`${L}/career/roadmap`, { query: { role }, signal });
}
export async function createCareerGoals(role: string, skills: string[]): Promise<CreatedGoal[]> {
  return (await apiJson<{ created: CreatedGoal[] }>(`${L}/career/roadmap/goals`, { method: "POST", body: { role, skills } })).created;
}
export function reviewResume(text: string, role: string): Promise<ResumeReview> {
  return apiJson<ResumeReview>(`${L}/career/resume-review`, { method: "POST", body: { text, role } });
}
export function analyzeJob(text: string, role?: string): Promise<JobAnalysis> {
  return apiJson<JobAnalysis>(`${L}/career/job-analysis`, { method: "POST", body: { text, ...(role ? { role } : {}) } });
}

// ---------------------------------------------------------------- interviews
export function startInterview(body: { role: string; level: Level; kind: InterviewKind; count: number }): Promise<Interview> {
  return apiJson<Interview>(`${L}/interviews`, { method: "POST", body });
}
export function listInterviews(signal?: AbortSignal): Promise<{ items: InterviewListItem[] }> {
  return apiJson(`${L}/interviews`, { signal });
}
export function getInterview(id: string, signal?: AbortSignal): Promise<Interview> {
  return apiJson<Interview>(`${L}/interviews/${enc(id)}`, { signal });
}
export function answerInterview(id: string, questionId: string, answer: string): Promise<AnswerEvaluation> {
  return apiJson<AnswerEvaluation>(`${L}/interviews/${enc(id)}/answer`, { method: "POST", body: { question_id: questionId, answer } });
}
export function finishInterview(id: string): Promise<Interview> {
  return apiJson<Interview>(`${L}/interviews/${enc(id)}/finish`, { method: "POST" });
}
