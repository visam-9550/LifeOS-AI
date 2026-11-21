"""Composition root: builds every repository/service once and exposes them via FastAPI dependencies."""
from dataclasses import dataclass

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
from app.repositories.learning_repository import LearningGoalRepository, LearningProgressRepository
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



def build_container(settings: Settings, db: Database, llm: LLMProvider | None = None,
                    providers: ProviderStatus | None = None) -> Container:
    llm = llm or build_llm_service(settings)
    users, sessions = UserRepository(db), SessionRepository(db)
    conversations, messages = ConversationRepository(db), MessageRepository(db)
    context = ContextService(settings, messages, conversations, llm)
    classifier = IntentClassifier(llm)
    titles = TitleService(llm, conversations)
    nodes = AssistantNodes(users=users, context=context, classifier=classifier, responder=ResponseGenerator(llm),
                           messages=messages, conversations=conversations,
                           is_executable=lambda i: agents.is_executable(i))  # resolved late: `agents` is built below

    # --- Module 2: registries, permission/planning/execution services, execution graph nodes ---
    tools = ToolRegistry()
    planner_service = PlannerService(TaskRepository(db), ReminderRepository(db))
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
    register_default_tools(tools, planner=planner_service, finance=finance_service, memory=memory_service,
                           learning=learning_service, categorization=categorization,
                           budgets=budget_service, analytics=analytics_service, recurring=recurring_service,
                           statements=statement_service, goals=goal_service, insights=insights_service)
    agents = AgentRegistry(settings, tools)
    providers = providers or NoProvidersConnected()
    executions_repo, confirmations = ExecutionRepository(db), ConfirmationRepository(db)
    planning = PlanningService(settings, llm, tools, agents)
    permissions = PermissionService(tools=tools, agents=agents, users=users, confirmations=confirmations,
                                    providers=providers)
    executor = ToolExecutor(tools, ToolLogRepository(db), providers, ToolDefaults.from_settings(settings))
    execution_service = ExecutionService(settings=settings, executions=executions_repo, confirmations=confirmations,
                                         messages=messages, conversations=conversations, tools=tools, agents=agents,
                                         permissions=permissions, executor=executor, planning=planning,
                                         users=users)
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
                     learning_service=learning_service)
