"""MongoDB access via PyMongo's native async API (Motor is deprecated)."""
from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import Settings


# Retention: tool logs are diagnostics (90 days). Confirmation rows are purged 7 days after they expire;
# the execution record keeps the permanent outcome, so history survives.
TOOL_LOG_RETENTION_SECONDS = 90 * 24 * 3600
CONFIRMATION_RETENTION_SECONDS = 7 * 24 * 3600


class Database:
    """Thin wrapper exposing the collections used by the app (easy to fake in tests)."""

    def __init__(self, db: AsyncDatabase, client: AsyncMongoClient | None = None) -> None:
        self._db = db
        self._client = client
        self.users = db["users"]
        self.conversations = db["conversations"]
        self.messages = db["messages"]
        self.sessions = db["sessions"]
        self.execution_failures = db["execution_failures"]
        # Module 2
        self.execution_plans = db["execution_plans"]
        self.executions = db["executions"]
        self.tool_execution_logs = db["tool_execution_logs"]
        self.pending_confirmations = db["pending_confirmations"]
        # Module 2 domain data (all user-scoped)
        self.tasks = db["tasks"]
        self.reminders = db["reminders"]
        self.notifications = db["notifications"]
        self.research_reports = db["research_reports"]
        self.day_plans = db["day_plans"]
        self.shopping_items = db["shopping_items"]
        self.financial_transactions = db["financial_transactions"]
        self.budgets = db["budgets"]
        self.savings_goals = db["savings_goals"]
        self.financial_categories = db["financial_categories"]
        self.category_rules = db["category_rules"]
        self.financial_statements = db["financial_statements"]
        self.statement_import_jobs = db["statement_import_jobs"]
        self.financial_insights = db["financial_insights"]
        self.learning_goals = db["learning_goals"]
        self.learning_progress = db["learning_progress"]
        self.learning_profiles = db["learning_profiles"]
        self.email_connections = db["email_connections"]
        self.email_credentials = db["email_credentials"]
        self.email_oauth_states = db["email_oauth_states"]
        self.email_drafts = db["email_drafts"]
        self.email_thread_summaries = db["email_thread_summaries"]
        self.email_action_items = db["email_action_items"]
        self.email_execution_logs = db["email_execution_logs"]
        self.email_preferences = db["email_preferences"]
        self.email_priority_results = db["email_priority_results"]
        self.email_priority_feedback = db["email_priority_feedback"]
        self.skill_assessments = db["skill_assessments"]
        self.skill_assessment_results = db["skill_assessment_results"]
        self.learning_roadmaps = db["learning_roadmaps"]
        self.learning_lessons = db["learning_lessons"]
        self.learning_projects = db["learning_projects"]
        self.coding_submissions = db["coding_submissions"]
        self.interview_sessions = db["interview_sessions"]
        self.career_profiles = db["career_profiles"]
        self.learning_documents = db["learning_documents"]
        self.learning_chunks = db["learning_chunks"]
        self.tutor_sessions = db["tutor_sessions"]
        self.memories = db["memories"]

    async def ping(self) -> None:
        await self._db.command("ping")

    async def ensure_indexes(self) -> None:
        await self.users.create_index("email", unique=True, name="uniq_email")
        await self.conversations.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)], name="user_updated")
        await self.conversations.create_index([("user_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)],
                                              name="user_status_updated")
        await self.messages.create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)], name="conv_created")
        await self.messages.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created")
        # Idempotency safety net for retried sends (only documents that carry a client_request_id).
        await self.messages.create_index([("conversation_id", ASCENDING), ("client_request_id", ASCENDING)],
                                         unique=True, name="uniq_client_request",
                                         partialFilterExpression={"client_request_id": {"$type": "string"}})
        await self.sessions.create_index("token_hash", unique=True, name="uniq_token_hash")
        await self.sessions.create_index("user_id", name="session_user")
        await self.sessions.create_index("expires_at", expireAfterSeconds=0, name="ttl_expires")
        await self.execution_failures.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created")

        # --- Module 2 ---
        # One plan / one execution per user message: a retried chat request resumes instead of duplicating work.
        await self.execution_plans.create_index([("user_id", ASCENDING), ("user_message_id", ASCENDING)], unique=True,
                                                name="uniq_plan_per_message")
        await self.executions.create_index([("user_id", ASCENDING), ("user_message_id", ASCENDING)], unique=True,
                                           name="uniq_execution_per_message")
        await self.executions.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)], name="user_created")
        await self.executions.create_index([("user_id", ASCENDING), ("conversation_id", ASCENDING)], name="user_conversation")
        # The unique step claim is the duplicate-operation guard for tools.
        await self.tool_execution_logs.create_index(
            [("user_id", ASCENDING), ("execution_id", ASCENDING), ("step_id", ASCENDING)], unique=True, name="uniq_step_claim")
        await self.tool_execution_logs.create_index("created_at", expireAfterSeconds=TOOL_LOG_RETENTION_SECONDS,
                                                    name="ttl_tool_logs")
        await self.pending_confirmations.create_index([("user_id", ASCENDING), ("execution_id", ASCENDING)], unique=True,
                                                      name="uniq_confirmation_per_execution")
        await self.pending_confirmations.create_index("expires_at", expireAfterSeconds=CONFIRMATION_RETENTION_SECONDS,
                                                      name="ttl_confirmations")

        await self._ensure_domain_indexes()

    async def _ensure_domain_indexes(self) -> None:
        u, asc, desc = "user_id", ASCENDING, DESCENDING
        await self.tasks.create_index([(u, asc), ("status", asc), ("due_at", asc)], name="user_status_due")
        await self.tasks.create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.reminders.create_index([(u, asc), ("status", asc), ("next_run_at", asc)], name="user_status_next")
        # Cross-user scan used by the Phase 6 scheduler to find due reminders.
        await self.reminders.create_index([("status", asc), ("next_run_at", asc)], name="due_scan")
        await self.tasks.create_index([("status", asc), ("due_notified_at", asc), ("due_at", asc)], name="task_due_scan")
        await self.notifications.create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.notifications.create_index([(u, asc), ("dedupe_key", asc)], unique=True, name="uniq_alert")
        await self.notifications.create_index("expires_at", expireAfterSeconds=0, name="ttl_notification")
        await self.shopping_items.create_index([(u, asc), ("status", asc), ("created_at", asc)], name="user_status_created")
        await self.day_plans.create_index([(u, asc), ("date", asc)], unique=True, name="uniq_user_date")
        await self.research_reports.create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.research_reports.create_index([(u, asc), ("idempotency_key", asc)], unique=True, name="uniq_run",
                                                 partialFilterExpression={"idempotency_key": {"$type": "string"}})
        await self.financial_transactions.create_index([(u, asc), ("deleted_at", asc), ("occurred_on", desc)],
                                                       name="user_deleted_date")
        await self.financial_transactions.create_index([(u, asc), ("category", asc), ("occurred_on", desc)],
                                                       name="user_category_date")
        await self.financial_transactions.create_index([(u, asc), ("deleted_at", asc), ("description_key", asc)],
                                                       name="user_description_key")
        # Imported rows carry an import_key; unique per user so re-running or racing an import cannot duplicate records.
        await self.financial_transactions.create_index([(u, asc), ("import_key", asc)], unique=True, name="uniq_import_key",
                                                       partialFilterExpression={"import_key": {"$type": "string"}})
        await self.budgets.create_index([(u, asc), ("category", asc), ("currency", asc), ("period", asc)], unique=True,
                                        name="uniq_budget")
        await self.savings_goals.create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.financial_categories.create_index([(u, asc), ("slug", asc)], unique=True, name="uniq_user_category")
        await self.category_rules.create_index([(u, asc), ("pattern_key", asc)], unique=True, name="uniq_user_rule")
        await self.financial_statements.create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.financial_statements.create_index([(u, asc), ("sha256", asc)], name="user_sha")
        # One parsed-rows document per statement: extracting twice (or racing) cannot produce two sets of rows.
        await self.financial_insights.create_index([(u, asc), ("key", asc)], unique=True, name="uniq_insight_key")
        await self.statement_import_jobs.create_index([(u, asc), ("statement_id", asc)], unique=True, name="uniq_job_per_statement")
        await self.learning_goals.create_index([(u, asc), ("status", asc), ("created_at", desc)], name="user_status_created")
        await self.learning_progress.create_index([(u, asc), ("goal_id", asc), ("created_at", desc)], name="user_goal_created")
        await self.learning_profiles.create_index([(u, asc)], unique=True, name="uniq_profile_per_user")
        await self.email_connections.create_index([(u, asc), ("provider", asc), ("email", asc)], unique=True, name="uniq_account")
        await self.email_credentials.create_index([(u, asc), ("connection_id", asc)], unique=True, name="uniq_credentials")
        await self.email_oauth_states.create_index([("state_hash", asc)], unique=True, name="uniq_state")
        await self.email_oauth_states.create_index("expires_at", expireAfterSeconds=0, name="ttl_state")
        await self.email_drafts.create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.email_thread_summaries.create_index([(u, asc), ("connection_id", asc), ("thread_id", asc), ("version", asc)], unique=True, name="uniq_summary")
        await self.email_action_items.create_index([(u, asc), ("dedupe_key", asc)], unique=True, name="uniq_action")
        await self.email_action_items.create_index([(u, asc), ("status", asc), ("created_at", desc)], name="user_status_created")
        await self.email_execution_logs.create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.email_preferences.create_index([(u, asc), ("connection_id", asc)], unique=True, name="uniq_prefs")
        await self.email_priority_results.create_index([(u, asc), ("connection_id", asc), ("message_id", asc)], unique=True, name="uniq_priority")
        await self.email_priority_results.create_index([(u, asc), ("connection_id", asc), ("received_at", desc)], name="user_received")
        await self.email_priority_results.create_index("expires_at", expireAfterSeconds=0, name="ttl_priority")  # verdicts are metadata + short text, kept 90 days
        await self.email_priority_feedback.create_index([(u, asc), ("connection_id", asc), ("created_at", asc)], name="user_feedback")
        await self.email_priority_feedback.create_index("expires_at", expireAfterSeconds=0, name="ttl_feedback")
        for name in ("skill_assessments", "learning_roadmaps", "learning_projects", "coding_submissions", "interview_sessions",
                     "learning_documents", "tutor_sessions"):
            await getattr(self, name).create_index([(u, asc), ("created_at", desc)], name="user_created")
        await self.skill_assessment_results.create_index([(u, asc), ("skill_key", asc), ("created_at", desc)], name="user_skill_created")
        await self.skill_assessment_results.create_index([(u, asc), ("assessment_id", asc)], name="user_assessment")
        await self.learning_roadmaps.create_index([(u, asc), ("goal_id", asc), ("version", desc)], unique=True, name="uniq_roadmap_version")
        await self.learning_lessons.create_index([(u, asc), ("roadmap_id", asc), ("lesson_id", asc)], unique=True, name="uniq_lesson")
        await self.career_profiles.create_index([(u, asc)], unique=True, name="uniq_career_per_user")
        await self.learning_chunks.create_index([(u, asc), ("document_id", asc), ("position", asc)], name="user_doc_position")
        await self.learning_documents.create_index([(u, asc), ("sha256", asc)], unique=True, name="uniq_document_hash")
        await self.memories.create_index([(u, asc), ("deleted_at", asc), ("category", asc)], name="user_deleted_category")
        # Soft-deleted memories are purged 30 days after deletion (the field is only set on deleted documents).
        await self.memories.create_index("purge_at", expireAfterSeconds=0, name="ttl_purge")

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()


def create_database(settings: Settings) -> Database:
    client = AsyncMongoClient(settings.mongodb_url, tz_aware=True, serverSelectionTimeoutMS=4000)
    return Database(client[settings.mongodb_database], client)
