"""Tools: deterministic business operations behind a validated, permissioned executor.

`register_default_tools` registers every real tool whose service is provided. A specialist agent only becomes executable
when it has at least one registered tool. Research (and Shopping's product search) are registered only when a web search provider is configured; the shopping list always is.
"""
from typing import TYPE_CHECKING

from app.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from app.services.analytics_service import AnalyticsService
    from app.services.budget_service import BudgetService
    from app.services.calendar_service import CalendarService
    from app.services.categorization_service import CategorizationService
    from app.services.finance_service import FinanceService
    from app.services.goal_service import GoalService
    from app.services.insights_service import InsightsService
    from app.services.learning.profile_service import ProfileService
    from app.services.learning.suite import LearningSuite
    from app.services.mail.suite import MailSuite
    from app.services.learning_service import LearningService
    from app.services.memory_service import MemoryService
    from app.services.planner_service import PlannerService
    from app.services.recurring_service import RecurringService
    from app.services.research_service import ResearchService
    from app.services.shopping_service import ShoppingService
    from app.services.statement_service import StatementService


def register_default_tools(registry: ToolRegistry, *, planner: "PlannerService | None" = None,
                           finance: "FinanceService | None" = None, learning: "LearningService | None" = None,
                           memory: "MemoryService | None" = None,
                           categorization: "CategorizationService | None" = None,
                           budgets: "BudgetService | None" = None,
                           analytics: "AnalyticsService | None" = None, recurring: "RecurringService | None" = None,
                           statements: "StatementService | None" = None, goals: "GoalService | None" = None,
                           insights: "InsightsService | None" = None,
                           learning_profile: "ProfileService | None" = None, learning_suite: "LearningSuite | None" = None,
                           mail_suite: "MailSuite | None" = None, calendar: "CalendarService | None" = None,
                           research: "ResearchService | None" = None, research_timeout: float = 180.0,
                           shopping: "ShoppingService | None" = None) -> None:
    if planner is not None:
        from app.tools.planner import register as register_planner
        register_planner(registry, planner)
    if finance is not None:
        from app.tools.finance import register as register_finance
        assert all((categorization, budgets, analytics, recurring, statements, goals, insights)), "the finance tools need their services"
        register_finance(registry, finance, categorization, budgets, analytics, recurring, statements, goals, insights)
    if learning is not None:
        from app.tools.learning import register as register_learning
        register_learning(registry, learning, learning_profile)
        if learning_suite is not None:
            from app.tools.learning.m4 import register as register_m4
            register_m4(registry, learning_suite)
    if mail_suite is not None:
        from app.tools.email import register as register_email
        register_email(registry, mail_suite)
    if calendar is not None:
        from app.tools.calendar import register as register_calendar
        register_calendar(registry, calendar)
    if research is not None and research.available:
        from app.tools.research import register as register_research
        register_research(registry, research, timeout=research_timeout)
    if shopping is not None:
        from app.tools.shopping import register as register_shopping
        register_shopping(registry, shopping, research)
    if memory is not None:
        from app.tools.memory import register as register_memory
        register_memory(registry, memory)
