import type { AgentName, ExecutionStatus, Intent } from "@/types";

export const AGENT_LABELS: Record<AgentName, string> = {
  general_assistant: "General Assistant",
  planner_agent: "Planner Agent",
  finance_agent: "Finance Agent",
  learning_agent: "Learning Agent",
  email_agent: "Email Agent",
  calendar_agent: "Calendar Agent",
  memory_agent: "Memory Agent",
  research_agent: "Research Agent",
  shopping_agent: "Shopping Agent",
};

export function agentLabel(agent: string): string {
  return AGENT_LABELS[agent as AgentName] ?? agent.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function intentLabel(intent: Intent | string): string {
  return intent.charAt(0) + intent.slice(1).toLowerCase();
}

export const STATUS_LABELS: Record<ExecutionStatus, string> = {
  completed: "Answered directly",
  handoff_prepared: "Agent handoff prepared",
  clarification_needed: "Clarification needed",
  awaiting_confirmation: "Waiting for your confirmation",
  executed: "Completed",
  partially_executed: "Partially completed",
  execution_failed: "Could not complete",
  execution_cancelled: "Cancelled",
  execution_pending: "In progress",
};

export function statusLabel(status: ExecutionStatus | undefined): string | null {
  return status ? STATUS_LABELS[status] ?? status : null;
}

export function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function formatFullDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleString();
}

export function relativeTime(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const seconds = Math.max(0, Math.round((now - then) / 1000));
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(then).toLocaleDateString([], { month: "short", day: "numeric" });
}
