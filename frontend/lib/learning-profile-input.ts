import { LEVELS, splitList } from "@/lib/learning-format";
import type { Goal, GoalInput, GoalPatch, Level, Priority, SkillIn } from "@/types/learning";

export function isLevel(value: string): value is Level {
  return (LEVELS as readonly string[]).includes(value);
}

/**
 * "Python: intermediate, SQL, Git (beginner)" -> skills. A level word that is not a level is reported, never dropped silently, and no
 * level is ever guessed: a skill without a level stays without one.
 */
export function parseSkills(text: string): { skills: SkillIn[]; errors: string[] } {
  const skills: SkillIn[] = [];
  const errors: string[] = [];
  for (const item of splitList(text)) {
    const m = /^(.+?)\s*(?::|=|\()\s*([A-Za-z]+)\)?$/.exec(item);
    if (!m) { skills.push({ name: item }); continue; }
    const level = m[2].toLowerCase();
    if (isLevel(level)) skills.push({ name: m[1].trim(), level });
    else errors.push(`"${m[2]}" is not a level for ${m[1].trim()}; use beginner, intermediate or advanced`);
  }
  return { skills, errors };
}

export interface GoalFormValues { topic: string; level: string; target_date: string; hours_per_week: string; target_role: string; skills: string; priority: string }

export function goalToForm(g?: Goal): GoalFormValues {
  return { topic: g?.topic ?? "", level: g?.level ?? "", target_date: g?.target_date ?? "", hours_per_week: g?.hours_per_week ? String(g.hours_per_week) : "", target_role: g?.target_role ?? "", skills: (g?.skills ?? []).join(", "), priority: g?.priority ?? "" };
}

/** Returns an error message, or null when the values are acceptable. */
export function validateGoal(v: GoalFormValues): string | null {
  if (!v.topic.trim()) return "Give the goal a topic.";
  if (v.hours_per_week.trim()) {
    const n = Number(v.hours_per_week);
    if (!Number.isInteger(n) || n < 1 || n > 60) return "Hours per week must be a whole number from 1 to 60.";
  }
  if (v.target_date && !/^\d{4}-\d{2}-\d{2}$/.test(v.target_date)) return "Use a valid target date.";
  return null;
}

export function goalInput(v: GoalFormValues): GoalInput {
  const skills = splitList(v.skills);
  return {
    topic: v.topic.trim(),
    ...(v.level ? { level: v.level as Level } : {}),
    ...(v.target_date ? { target_date: v.target_date } : {}),
    ...(v.hours_per_week.trim() ? { hours_per_week: Number(v.hours_per_week) } : {}),
    ...(v.target_role.trim() ? { target_role: v.target_role.trim() } : {}),
    ...(skills.length ? { skills } : {}),
    ...(v.priority ? { priority: v.priority as Priority } : {}),
  };
}

/** Only what changed, so an edit never overwrites fields the user did not touch. */
export function goalDiff(goal: Goal, v: GoalFormValues): GoalPatch {
  const patch: GoalPatch = {};
  const before = goalToForm(goal);
  if (v.topic.trim() !== before.topic) patch.topic = v.topic.trim();
  if (v.level !== before.level && v.level) patch.level = v.level as Level;
  if (v.target_date !== before.target_date) { if (v.target_date) patch.target_date = v.target_date; else patch.clear_target_date = true; }
  if (v.hours_per_week.trim() !== before.hours_per_week && v.hours_per_week.trim()) patch.hours_per_week = Number(v.hours_per_week);
  if (v.target_role.trim() !== before.target_role) patch.target_role = v.target_role.trim();
  if (v.priority !== before.priority && v.priority) patch.priority = v.priority as Priority;
  if (JSON.stringify(splitList(v.skills)) !== JSON.stringify(goal.skills)) patch.skills = splitList(v.skills);
  return patch;
}
