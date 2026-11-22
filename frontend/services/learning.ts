import { apiJson } from "@/services/api-client";
import type {
  Assessment, AssessmentCreate, AssessmentListItem, AssessmentResults, AnswerIn, Goal, GoalInput, GoalPatch, Lesson, LessonComplete, Overview,
  Profile, ProfileCreate, ProfilePatch, Recommendation, Roadmap, RoadmapListItem, RoadmapPatch, Level,
} from "@/types/learning";

const enc = encodeURIComponent;
export const L = "/learning";

// ---------------------------------------------------------------- overview
export function getOverview(signal?: AbortSignal): Promise<Overview> {
  return apiJson<Overview>(`${L}/overview`, { signal });
}
/** Rejects with a 404 ApiError when there is no active roadmap yet. */
export function getRecommendation(signal?: AbortSignal): Promise<Recommendation> {
  return apiJson<Recommendation>(`${L}/recommendations`, { signal });
}

// ---------------------------------------------------------------- profile and goals
/** Rejects with a 404 ApiError (code `learning_profile_not_found`) before the profile is set up. */
export function getProfile(signal?: AbortSignal): Promise<Profile> {
  return apiJson<Profile>(`${L}/profile`, { signal });
}
export function createProfile(body: ProfileCreate): Promise<Profile> {
  return apiJson<Profile>(`${L}/profile`, { method: "POST", body });
}
export function patchProfile(body: ProfilePatch): Promise<Profile> {
  return apiJson<Profile>(`${L}/profile`, { method: "PATCH", body });
}
export function listGoals(signal?: AbortSignal): Promise<{ items: Goal[] }> {
  return apiJson(`${L}/goals`, { signal });
}
export function createGoal(body: GoalInput): Promise<Goal> {
  return apiJson<Goal>(`${L}/goals`, { method: "POST", body });
}
export function updateGoal(id: string, patch: GoalPatch): Promise<Goal> {
  return apiJson<Goal>(`${L}/goals/${enc(id)}`, { method: "PATCH", body: patch });
}

// ---------------------------------------------------------------- roadmaps and lessons
export function createRoadmap(goal: string, level?: Level): Promise<Roadmap> {
  return apiJson<Roadmap>(`${L}/roadmaps/v2`, { method: "POST", body: { goal, ...(level ? { level } : {}) } });
}
export function listRoadmaps(goal?: string, signal?: AbortSignal): Promise<{ items: RoadmapListItem[] }> {
  return apiJson(`${L}/roadmaps`, { query: { goal }, signal });
}
export function getRoadmap(id: string, signal?: AbortSignal): Promise<Roadmap> {
  return apiJson<Roadmap>(`${L}/roadmaps/${enc(id)}`, { signal });
}
export function patchRoadmap(id: string, patch: RoadmapPatch): Promise<Roadmap> {
  return apiJson<Roadmap>(`${L}/roadmaps/${enc(id)}`, { method: "PATCH", body: patch });
}
/** `lessonId` is the composite `<roadmapId>:<lessonId>` exactly as the roadmap returns it. */
export function getLesson(lessonId: string, signal?: AbortSignal): Promise<Lesson> {
  return apiJson<Lesson>(`${L}/lessons/${enc(lessonId)}`, { signal });
}
export function completeLesson(lessonId: string, answers?: Record<string, string>): Promise<LessonComplete> {
  return apiJson<LessonComplete>(`${L}/lessons/${enc(lessonId)}/complete`, { method: "POST", body: answers && Object.keys(answers).length ? { answers } : {} });
}

// ---------------------------------------------------------------- assessments
export function createAssessment(body: AssessmentCreate): Promise<Assessment> {
  return apiJson<Assessment>(`${L}/assessments`, { method: "POST", body });
}
export function listAssessments(signal?: AbortSignal): Promise<{ items: AssessmentListItem[] }> {
  return apiJson(`${L}/assessments`, { signal });
}
export function getAssessment(id: string, signal?: AbortSignal): Promise<Assessment> {
  return apiJson<Assessment>(`${L}/assessments/${enc(id)}`, { signal });
}
export function submitAssessment(id: string, answers: AnswerIn[]): Promise<AssessmentResults> {
  return apiJson<AssessmentResults>(`${L}/assessments/${enc(id)}/submit`, { method: "POST", body: { answers } });
}
export function getAssessmentResults(id: string, signal?: AbortSignal): Promise<AssessmentResults> {
  return apiJson<AssessmentResults>(`${L}/assessments/${enc(id)}/results`, { signal });
}
