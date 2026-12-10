"""Composition root: builds every repository/service once and exposes them via FastAPI dependencies."""
from dataclasses import dataclass
from typing import Any

from app.agents.registry import AgentRegistry
from app.agents.supervisor.intent_classifier import IntentClassifier
from app.agents.supervisor.response_generator import ResponseGenerator
from app.core.config import Settings
from app.core.database import Database
from app.graphs.assistant_graph import build_assistant_graph
from app.graphs.execution_nodes import ExecutionNodes
from app.graphs.nodes import AssistantNodes
from app.middleware.rate_limit import RateLimiter
from app.repositories.confirmation_repository import ConfirmationRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.execution_repository import ExecutionRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.category_repository import CategoryRepository, CategoryRuleRepository
from app.repositories.finance_repository import BudgetRepository, SavingsGoalRepository, TransactionRepository
from app.repositories.insight_repository import InsightRepository
from app.repositories.learning_repository import LearningGoalRepository, LearningProfileRepository, LearningProgressRepository
from app.repositories.memory_repository import MemoryRepository
from app.repositories.statement_repository import ImportJobRepository, StatementRepository
from app.repositories.planner_repository import ReminderRepository, TaskRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.tool_log_repository import ToolLogRepository
from app.repositories.user_repository import UserRepository
from app.services.assistant_service import AssistantService
from app.services.auth_service import AuthService
from app.services.context_service import ContextService
from app.services.conversation_service import ConversationService
from app.services.execution_service import ExecutionService
from app.services.analytics_service import AnalyticsService
from app.services.budget_service import BudgetService
from app.services.categorization_service import CategorizationService
from app.services.category_classifier import CategoryClassifier
from app.services.finance_service import FinanceService
from app.services.goal_service import GoalService
from app.services.insight_explainer import InsightExplainer
from app.services.insights_service import InsightsService
from app.repositories.owned import OwnedRepository
from app.services.learning.assessment_service import AssessmentService
from app.learning.rag.embeddings import build_embedder
from app.learning.rag.retriever import Retriever
from app.learning.rag.vector_store import QdrantStore
import httpx

from app.calendar.google import GoogleCalendarClient
from app.mail.crypto import TokenCipher
from app.services.calendar_service import CalendarService
from app.research.reader import PageReader
from app.research.search import build_search_provider
from app.services.research_service import ResearchService
from app.services.shopping_service import ShoppingService
from app.services.notification_service import NotificationService
from app.services.reminder_calendar_sync import ReminderCalendarSync
from app.services.reminder_scheduler import ReminderScheduler
from app.mail.providers.gmail import GmailProvider
from app.mail.providers.registry import EmailProviderRegistry
from app.mail.repositories import ConnectionRepository, CredentialRepository, OAuthStateRepository
from app.repositories.owned import OwnedRepository
from app.services.mail.account_service import AccountService
from app.services.mail.action_service import ActionService
from app.mail.scanner import build_scanner
from app.services.mail.attachment_service import AttachmentService
from app.services.mail.audit_log import MailAudit
from app.services.mail.followup_service import FollowUpService, MailInsights
from app.services.mail.classifier_service import ClassifierService
from app.services.mail.counts_service import MailCounts
from app.services.mail.preference_service import PreferenceService
from app.services.mail.priority_service import PriorityService
from app.services.mail.draft_service import DraftService
from app.services.mail.send_service import SendService
from app.services.mail.thread_service import ThreadService
from app.services.mail.search_service import SearchService
from app.services.mail.status import EmailProviderStatus
from app.services.mail.suite import MailSuite
from app.services.mail.token_manager import TokenManager
from app.services.learning.adaptive_service import AdaptiveService
from app.services.learning.career_service import CareerService
from app.services.learning.coding_service import CodingService
from app.services.learning.document_service import DocumentService
from app.services.learning.interview_service import InterviewService
from app.services.learning.lesson_service import LessonService, OverviewService
from app.services.learning.tutor_service import TutorService
from app.services.learning.profile_service import AssessmentRecorder, ProfileService
from app.services.learning.roadmap_service import RoadmapService
from app.services.learning.suite import LearningSuite
from app.services.learning_content import LearningContentGenerator
from app.services.learning_service import LearningService
from app.services.llm_service import LLMProvider, build_llm_service
from app.services.memory_service import MemoryService
from app.services.permission_service import PermissionService
from app.services.planner_service import PlannerService
from app.services.recurring_service import RecurringService
from app.services.statement_service import StatementService
from app.services.planning_service import PlanningService
from app.services.title_service import TitleService
from app.schemas.intent import Intent
from app.services.user_service import UserService
from app.statements import default_registry
from app.storage import LocalFileStore
from app.tools import register_default_tools
from app.tools.executor import ToolExecutor
from app.tools.providers import NoProvidersConnected, ProviderStatus
from app.tools.registry import ToolDefaults, ToolRegistry


@dataclass
class Container:
    settings: Settings
    db: Database
    llm: LLMProvider
    rate_limiter: RateLimiter
    users: UserRepository
    sessions: SessionRepository
    auth_service: AuthService
    user_service: UserService
    conversation_service: ConversationService
    assistant_service: AssistantService
    title_service: TitleService
    # Module 2
    tools: ToolRegistry
    agents: AgentRegistry
    execution_service: ExecutionService
    planner_service: PlannerService
    finance_service: FinanceService
    categorization_service: CategorizationService
    budget_service: BudgetService
    analytics_service: AnalyticsService
    recurring_service: RecurringService
    statement_service: StatementService
    goal_service: GoalService
    insights_service: InsightsService
    memory_service: MemoryService
    learning_service: LearningService
    learning_profile_service: ProfileService
    learning: LearningSuite
    mail: MailSuite
    calendar: CalendarService | None = None
    notifications: Any = None
    reminder_scheduler: Any = None
    reminder_sync: Any = None
    research: ResearchService | None = None
    shopping: ShoppingService | None = None



def build_container(settings: Settings, db: Database, llm: LLMProvider | None = None,
                    providers: ProviderStatus | None = None) -> Container:
    llm = llm or build_llm_service(settings)
    users, sessions = UserRepository(db), SessionRepository(db)
    conversations, messages = ConversationRepository(db), MessageRepository(db)
    context = ContextService(settings, messages, conversations, llm)
    classifier = IntentClassifier(llm)
    titles = TitleService(llm, conversations)
    nodes = AssistantNodes(users=users, context=context, classifier=classifier, responder=ResponseGenerator(llm, settings),
                           messages=messages, conversations=conversations,
                           is_executable=lambda i: agents.is_executable(i))  # resolved late: `agents` is built below

    # --- Module 2: registries, permission/planning/execution services, execution graph nodes ---
    tools = ToolRegistry()
    planner_service = PlannerService(TaskRepository(db), ReminderRepository(db), OwnedRepository(db.day_plans), llm)
    planner_service.users = users
    transactions_repo = TransactionRepository(db)
    categorization = CategorizationService(CategoryRepository(db), CategoryRuleRepository(db), transactions_repo,
                                           CategoryClassifier(llm))
    finance_service = FinanceService(transactions_repo, categorization)
    goal_service = GoalService(SavingsGoalRepository(db))
    budget_service = BudgetService(BudgetRepository(db), transactions_repo, categorization)
    analytics_service = AnalyticsService(transactions_repo, categorization)
    recurring_service = RecurringService(transactions_repo)
    insights_service = InsightsService(analytics=analytics_service, budgets=budget_service, recurring=recurring_service,
                                       goals=goal_service, insights=InsightRepository(db), explainer=InsightExplainer(llm))
    statement_service = StatementService(
        settings=settings, statements=StatementRepository(db), jobs=ImportJobRepository(db), transactions=transactions_repo,
        categorization=categorization, files=LocalFileStore(settings.statement_storage_dir), parsers=default_registry())
    memory_service = MemoryService(MemoryRepository(db))
    learning_service = LearningService(LearningGoalRepository(db), LearningProgressRepository(db), LearningContentGenerator(llm))
    profile_repo = LearningProfileRepository(db)
    learning_profile_service = ProfileService(profile_repo)
    progress_repo = LearningProgressRepository(db)
    roadmap_service = RoadmapService(OwnedRepository(db.learning_roadmaps), progress_repo, learning_service, learning_profile_service, llm)
    assessments_repo = OwnedRepository(db.skill_assessments)
    embedder, vector_store = build_embedder(settings), QdrantStore(settings)
    docs_repo, chunks_repo = OwnedRepository(db.learning_documents), OwnedRepository(db.learning_chunks)
    retriever = Retriever(settings, embedder, vector_store, docs_repo, chunks_repo)
    career_service = CareerService(OwnedRepository(db.career_profiles), learning_profile_service, learning_service, llm)
    lesson_service = LessonService(settings, roadmap_service, OwnedRepository(db.learning_lessons), progress_repo, llm)
    learning_suite = LearningSuite(
        profile=learning_profile_service,
        assessments=AssessmentService(settings, assessments_repo, OwnedRepository(db.skill_assessment_results),
                                      AssessmentRecorder(profile_repo), llm),
        roadmaps=roadmap_service,
        lessons=lesson_service,
        documents=DocumentService(settings, docs_repo, chunks_repo, LocalFileStore(settings.rag_storage_dir), embedder, vector_store),
        retriever=retriever, store=vector_store,
        adaptive=AdaptiveService(settings, roadmap_service, learning_service, learning_profile_service, progress_repo, assessments_repo,
                                 OwnedRepository(db.skill_assessment_results), OwnedRepository(db.learning_roadmaps)),
        coding=CodingService(OwnedRepository(db.coding_submissions), OwnedRepository(db.learning_projects), learning_service,
                             learning_profile_service, llm),
        career=career_service, interviews=InterviewService(OwnedRepository(db.interview_sessions), career_service, llm),
        tutor=TutorService(settings, OwnedRepository(db.tutor_sessions), learning_profile_service, lesson_service, retriever, llm),
        overview=OverviewService(LearningGoalRepository(db), roadmap_service, OwnedRepository(db.learning_progress), assessments_repo,
                                 learning_profile_service))
    mail_http = httpx.AsyncClient(follow_redirects=False)
    mail_connections = ConnectionRepository(db.email_connections)
    mail_credentials = CredentialRepository(db.email_credentials, TokenCipher.from_settings(settings))
    mail_registry = EmailProviderRegistry()
    mail_tokens = TokenManager(mail_connections, mail_credentials, mail_registry)
    mail_registry.register(GmailProvider(settings, mail_http, mail_tokens))
    mail_accounts = AccountService(settings, mail_connections, mail_credentials, OAuthStateRepository(db.email_oauth_states), mail_registry)
    mail_audit = MailAudit(OwnedRepository(db.email_execution_logs))
    mail_search = SearchService(settings, mail_accounts, mail_registry, mail_audit)
    mail_suite = MailSuite(registry=mail_registry, tokens=mail_tokens, connections=mail_connections, credentials=mail_credentials, http=mail_http,
                           accounts=mail_accounts, audit_log=mail_audit, search=mail_search)
    mail_suite.threads = ThreadService(settings, mail_search, OwnedRepository(db.email_thread_summaries), mail_audit, llm)
    mail_suite.classifier = ClassifierService(settings, mail_search, OwnedRepository(db.email_thread_summaries), mail_audit, llm)
    mail_suite.preferences = PreferenceService(OwnedRepository(db.email_preferences), OwnedRepository(db.email_priority_feedback))
    mail_suite.priority = PriorityService(settings, mail_search, mail_suite.preferences, OwnedRepository(db.email_priority_results), OwnedRepository(db.email_priority_feedback),
                                          mail_audit, llm)
    mail_suite.actions = ActionService(mail_search, OwnedRepository(db.email_action_items), planner_service, users, mail_audit, llm,
                                       scans=OwnedRepository(db.email_thread_summaries))
    mail_suite.drafts = DraftService(settings, OwnedRepository(db.email_drafts), mail_accounts, mail_search, LocalFileStore(settings.email_attachment_storage_dir), mail_audit, llm,
                                     actions=mail_suite.actions, prefs=mail_suite.preferences)
    mail_suite.sender = SendService(mail_suite.drafts, OwnedRepository(db.email_drafts), mail_accounts, mail_search, mail_audit)
    mail_suite.attachments = AttachmentService(settings, mail_search, mail_suite.drafts, OwnedRepository(db.email_drafts), LocalFileStore(settings.email_attachment_storage_dir),
                                               build_scanner(settings), mail_audit, llm)
    mail_suite.followups = FollowUpService(settings, mail_search, mail_suite.actions, mail_audit)
    mail_suite.counts = MailCounts(settings, mail_search, OwnedRepository(db.email_action_items), OwnedRepository(db.email_drafts), mail_suite.priority, mail_suite.followups)
    mail_suite.insights = MailInsights(settings, mail_search, OwnedRepository(db.email_thread_summaries), OwnedRepository(db.email_drafts), OwnedRepository(db.email_action_items))
    calendar_service = CalendarService(settings, mail_accounts, mail_connections, GoogleCalendarClient(settings, mail_http, mail_tokens), users)
    mail_suite.actions.calendar = calendar_service
    planner_service.calendar = calendar_service  # meetings are busy time when planning a day
    notifications = NotificationService(OwnedRepository(db.notifications))
    reminder_scheduler = ReminderScheduler(settings, db.reminders, db.tasks, users, notifications)
    reminder_sync = ReminderCalendarSync(calendar_service, users, db.reminders)
    planner_service.on_reminder_change = reminder_sync.on_change
    research_http = httpx.AsyncClient(follow_redirects=False)
    research_service = ResearchService(build_search_provider(settings, research_http),
                                       PageReader(research_http, max_bytes=settings.research_fetch_max_bytes),
                                       OwnedRepository(db.research_reports), llm, max_sources=settings.research_max_sources)
    shopping_service = ShoppingService(OwnedRepository(db.shopping_items), research_service, llm)
    register_default_tools(tools, planner=planner_service, finance=finance_service, memory=memory_service,
                           learning=learning_service, categorization=categorization,
                           budgets=budget_service, analytics=analytics_service, recurring=recurring_service,
                           statements=statement_service, goals=goal_service, insights=insights_service,
                           learning_profile=learning_profile_service, learning_suite=learning_suite, mail_suite=mail_suite,
                           calendar=calendar_service, research=research_service, research_timeout=settings.research_tool_timeout_seconds,
                           shopping=shopping_service)
    agents = AgentRegistry(settings, tools)
    providers = providers or EmailProviderStatus(mail_connections)
    executions_repo, confirmations = ExecutionRepository(db), ConfirmationRepository(db)
    planning = PlanningService(settings, llm, tools, agents)
    permissions = PermissionService(tools=tools, agents=agents, users=users, confirmations=confirmations,
                                    providers=providers)
    executor = ToolExecutor(tools, ToolLogRepository(db), providers, ToolDefaults.from_settings(settings))
    execution_service = ExecutionService(settings=settings, executions=executions_repo, confirmations=confirmations,
                                         messages=messages, conversations=conversations, tools=tools, agents=agents,
                                         permissions=permissions, executor=executor, planning=planning,
                                         users=users)
    mail_suite.sender.attach(execution_service, planning)
    execution_nodes = ExecutionNodes(planning=planning, executions=execution_service)

    def is_executable(intent) -> bool:
        return bool(agents.executable_intents([i for i in intent.intents if i is not Intent.GENERAL]))

    graph = build_assistant_graph(nodes, execution_nodes, is_executable)
    assistant = AssistantService(settings=settings, conversations=conversations, messages=messages, context=context,
                                 classifier=classifier, graph=graph, titles=titles)
    return Container(settings=settings, db=db, llm=llm, rate_limiter=RateLimiter(settings.rate_limit_enabled),
                     users=users, sessions=sessions, auth_service=AuthService(settings, users, sessions),
                     user_service=UserService(users),
                     conversation_service=ConversationService(conversations, messages),
                     assistant_service=assistant, title_service=titles, tools=tools, agents=agents,
                     execution_service=execution_service, planner_service=planner_service,
                     finance_service=finance_service, categorization_service=categorization, budget_service=budget_service, analytics_service=analytics_service,
                     recurring_service=recurring_service, statement_service=statement_service, goal_service=goal_service, insights_service=insights_service, memory_service=memory_service,
                     learning_service=learning_service, learning_profile_service=learning_profile_service, learning=learning_suite, mail=mail_suite, calendar=calendar_service,
                     notifications=notifications, reminder_scheduler=reminder_scheduler, reminder_sync=reminder_sync,
                     research=research_service, shopping=shopping_service)
