// Mirrors backend/app/schemas/*.py. Keep in sync with the API contract.

export type Theme = "light" | "dark" | "system";

export interface UserPreferences {
  theme: Theme;
  show_confidence: boolean;
  expand_analysis: boolean;
  /** IANA zone (e.g. "Asia/Kolkata") used to interpret dates and times in tasks, reminders and reports. */
  timezone: string;
  /** Mirror reminders into Google Calendar (phone alerts even when LifeOS is closed). */
  sync_reminders_to_calendar?: boolean;
  /** Working hours "Plan my day" fills (HH:MM, local). */
  planner_day_start?: string;
  planner_day_end?: string;
}

export interface User {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  is_verified: boolean;
  preferences: UserPreferences;
}

export interface UserUpdate {
  full_name?: string;
  preferences?: Partial<UserPreferences>;
}

export type ConversationStatus = "active" | "archived";

export interface Conversation {
  id: string;
  title: string;
  status: ConversationStatus;
  created_at: string;
  updated_at: string;
  last_message_at: string | null;
  last_message_preview: string | null;
}

export interface ConversationPage {
  items: Conversation[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

export const INTENTS = [
  "GENERAL", "PLANNER", "FINANCE", "LEARNING", "EMAIL", "CALENDAR", "MEMORY", "RESEARCH", "SHOPPING",
] as const;
export type Intent = (typeof INTENTS)[number];

export type AgentName =
  | "general_assistant" | "planner_agent" | "finance_agent" | "learning_agent" | "email_agent"
  | "calendar_agent" | "memory_agent" | "research_agent" | "shopping_agent";

export type ExecutionStatus =
  | "completed" | "handoff_prepared" | "clarification_needed"
  // Module 2: specialist execution
  | "awaiting_confirmation" | "executed" | "partially_executed" | "execution_failed" | "execution_cancelled"
  | "execution_pending";

export type ExecutionState =
  | "PENDING" | "PLANNING" | "AWAITING_CONFIRMATION" | "AUTHORIZED" | "RUNNING" | "PARTIALLY_COMPLETED"
  | "COMPLETED" | "FAILED" | "CANCELLED" | "EXPIRED";
export type StepState = "PENDING" | "RUNNING" | "SUCCEEDED" | "FAILED" | "SKIPPED";

export interface ExecutionStep {
  step_id: string;
  agent: Intent;
  action: string;
  description: string;
  status: StepState;
  requires_confirmation: boolean;
  depends_on: string[];
  input: Record<string, unknown>;
  summary: string | null;
  error_code: string | null;
  error_message: string | null;
}

/** Mirrors backend ExecutionOut. Status always comes from the persisted server record. */
export interface Execution {
  id: string;
  conversation_id: string;
  user_message_id: string;
  intent: string;
  status: ExecutionState;
  requires_confirmation: boolean;
  plan_hash: string | null;
  confirmation_expires_at: string | null;
  steps: ExecutionStep[];
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface ExtractedEntity {
  name: string;
  value: string;
}

/** Everything the "AI Analysis" panel shows. `confidence` is a model estimate, not a probability. */
export interface IntentAnalysis {
  primary_intent: Intent;
  intents: Intent[];
  target_agents: AgentName[];
  intent_reason: string;
  confidence?: number;
  requires_action?: boolean;
  requires_clarification?: boolean;
  clarification_question?: string | null;
  extracted_entities?: ExtractedEntity[];
  execution_status?: ExecutionStatus;
}

/** A question the assistant needs answered (required) or would like answered (optional); `options` are ready-made answers. */
export interface FollowUpQuestion {
  question: string;
  field: string | null;
  required: boolean;
  options: string[];
}

/** What comes after a reply: questions still needed before the request can be completed, one-click next steps, and links. */
export interface FollowUp {
  lead: string | null;
  questions: FollowUpQuestion[];
  suggestions: string[];
  links: { label: string; href: string }[];
}

export interface MessageMetadata {
  intents?: Intent[];
  confidence?: number;
  requires_clarification?: boolean;
  clarification_question?: string | null;
  execution_status?: ExecutionStatus;
  requires_action?: boolean;
  extracted_entities?: ExtractedEntity[];
  execution_summary?: string;
  execution?: Execution | null;
  follow_up?: FollowUp | null;
}

export interface ApiMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  intent: Intent | null;
  intent_reason: string | null;
  target_agents: AgentName[];
  status: string | null;
  metadata: MessageMetadata;
  created_at: string;
}

export interface MessagePage {
  items: ApiMessage[];
  has_more: boolean;
  next_cursor: string | null;
}

export interface ChatRequest {
  conversation_id?: string | null;
  content: string;
  client_request_id?: string;
}

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  user_message_id: string;
  response: string;
  primary_intent: Intent;
  intents: Intent[];
  target_agents: AgentName[];
  intent_reason: string;
  confidence: number;
  requires_action: boolean;
  requires_clarification: boolean;
  clarification_question: string | null;
  extracted_entities: ExtractedEntity[];
  execution_status: ExecutionStatus;
  execution?: Execution | null;
  follow_up?: FollowUp | null;
  created_at: string;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  llm_configured: boolean;
  llm_provider: string;
}

export interface ApiErrorDetail {
  field: string;
  message: string;
}

/** Message as rendered in the chat UI (server messages + optimistic ones). */
export interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  status: "sending" | "streaming" | "done" | "failed";
  /** Server-side outcome of the turn (e.g. "executed", "clarification_needed", "awaiting_confirmation"). */
  executionStatus?: ExecutionStatus;
  execution?: Execution | null;
  followUp?: FollowUp | null;
  error?: string;
  errorCode?: string;
  clientRequestId?: string;
}
