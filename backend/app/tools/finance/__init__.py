"""Finance tools: thin adapters from the framework to FinanceService. Results state what was recorded, never estimates."""
from app.schemas import analytics as an
from app.schemas import categories as cat
from app.schemas import statements as st
from app.schemas import finance as f
from app.schemas import insights as ins
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.services.analytics_service import AnalyticsService
from app.services.budget_service import BudgetService
from app.services.categorization_service import CategorizationService
from app.services.finance_service import FinanceService
from app.services.goal_service import GoalService, goal_view
from app.services.insights_service import InsightsService
from app.services.recurring_service import RecurringService
from app.services.statement_service import StatementService
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec
from app.utils.money import fmt
from app.utils.periods import local_today


def _tx_line(o: f.TransactionItem) -> str:
    return f"{o.date}  {o.type}  {o.display}  {o.category}" + (f"  ({o.description})" if o.description else "")


def _status_line(i: f.BudgetStatusItem) -> str:
    flag = " - OVER BUDGET" if i.over_budget else ""
    none = " (no transactions recorded in this period yet)" if i.transactions_counted == 0 else ""
    text = (f"{i.budget.category} ({i.period_start} to {i.period_end}): spent {fmt(i.spent, i.budget.currency)} of "
            f"{fmt(i.budget.limit, i.budget.currency)} ({i.percent_used}%), remaining {fmt(i.remaining, i.budget.currency)}{flag}{none}")
    extra = "".join(f"\n  ! {w}" for w in i.warnings) + ("\n  Note: more transactions exist than could be read, so spent is at least this much." if i.truncated else "")
    return text + extra


def _notes(notes: list[str]) -> str:
    return ("\n" + "\n".join(f"Note: {n}" for n in notes)) if notes else ""


def _summary_text(o: an.SummaryOut) -> str:
    scope = f" ({', '.join(o.included_categories)})" if o.included_categories else ""
    if not o.currencies:
        return f"Nothing to report for {o.period.label}{scope}." + _notes(o.notes)
    lines = [f"{o.period.label.capitalize()}{scope}, recorded transactions only:"]
    for c in o.currencies:
        bits = [f"spent {fmt(c.expense, c.currency)}", f"income {fmt(c.income, c.currency)}", f"net {fmt(c.net, c.currency)}",
                f"{c.transactions} transaction(s)", f"about {fmt(c.average_daily_expense, c.currency)} a day"]
        if c.savings_rate_percent is not None:
            bits.append(f"savings rate {c.savings_rate_percent}%")
        if c.comparison and c.comparison.expense_change_percent is not None:
            basis = "the same days of the previous period" if c.comparison.basis == "same_elapsed_days" else "the previous period"
            bits.append(f"spending {c.comparison.expense_change_percent:+d}% vs {basis}")
        lines.append(f"  {c.currency}: " + ", ".join(bits))
        if c.top_categories:
            lines.append("    Top categories: " + ", ".join(f"{t.category} {fmt(t.amount, c.currency)} ({t.percent}%)" for t in c.top_categories))
    return "\n".join(lines) + _notes(o.notes)


def _trend_text(o: an.TrendsOut) -> str:
    if not o.currencies:
        return f"No transactions are recorded in the last {o.months} months." + _notes(o.notes)
    lines = [f"Month by month (recorded transactions only):"]
    for c in o.currencies:
        lines.append(f"  {c.currency}:")
        for p in c.points:
            change = "" if p.expense_change_percent is None else f", {p.expense_change_percent:+d}% vs the month before"
            empty = " (nothing recorded)" if not p.transactions else ""
            lines.append(f"    {p.month}: spent {fmt(p.expense, c.currency)}, income {fmt(p.income, c.currency)}{change}{empty}"
                         + (" (in progress)" if p.in_progress else ""))
        if c.highest_expense_month:
            lines.append(f"    Highest spending month: {c.highest_expense_month}")
    return "\n".join(lines) + _notes(o.notes)


def _breakdown_text(o: an.CategoriesOut) -> str:
    if not o.currencies:
        return f"No {o.type}s are recorded for {o.period.label}." + _notes(o.notes)
    lines = [f"{o.type.capitalize()} by category for {o.period.label}:"]
    for c in o.currencies:
        lines.append(f"  {c.currency} (total {fmt(c.total, c.currency)}):")
        lines += [f"    {r.category}: {fmt(r.amount, c.currency)} ({r.percent}%, {r.transactions} transaction(s))" for r in c.rows]
    return "\n".join(lines) + _notes(o.notes)


def _recurring_text(o: an.RecurringOut) -> str:
    if not o.items:
        return "No recurring " + o.type + " pattern was found." + _notes(o.notes)
    lines = [f"Recurring {o.type}s found in your records:"]
    for i in o.items:
        lines.append(f"  {i.description} - {i.frequency}, about {fmt(i.typical_amount, i.currency)} ({i.confidence} confidence"
                     f"{'' if i.active else ', looks stopped'}); next expected {i.next_expected}. {i.evidence}")
    lines += [f"  Active recurring total: about {fmt(t.monthly_total, t.currency)} a month across {t.active_items} item(s)." for t in o.totals]
    return "\n".join(lines) + _notes(o.notes)


def _statement_text(o: st.StatementOut) -> str:
    c = o.row_counts
    next_step = {"uploaded": "It has been uploaded but not read yet: extract it in the Finance page.",
                 "extracted": "Review the extracted rows in the Finance page, approve the ones you want, then import.",
                 "in_review": "Finish reviewing in the Finance page, then import the approved rows.",
                 "imported": "It has been imported.", "rolled_back": "It was imported and then rolled back.",
                 "import_failed": "The import did not finish: run it again from the Finance page (nothing is duplicated).",
                 "failed": "It could not be read.", "importing": "An import is running."}[o.status]
    detail = (f" {c.total} row(s): {c.approved} approved, {c.pending} waiting, {c.duplicate} possible duplicate(s), {c.invalid} need fixing, "
              f"{c.rejected} rejected, {c.imported} imported.") if c.total else ""
    return f"'{o.filename}' ({o.currency}) is {o.status.replace('_', ' ')}.{detail} {next_step}" + (f" {o.error}" if o.error else "")


def _goal_text(g: f.SavingsItem) -> str:
    text = f"{g.name}: {fmt(g.saved, g.currency)} of {fmt(g.target, g.currency)} ({g.percent}%), remaining {fmt(g.remaining, g.currency)}"
    if g.status != "active":
        text += f" - {g.status}"
    if g.monthly_needed is not None and g.target_date:
        text += f"; about {fmt(g.monthly_needed, g.currency)} a month is needed to reach it by {g.target_date}"
        if g.on_track is not None:
            text += " (on track)" if g.on_track else f" (behind: recent contributions average {fmt(g.recent_monthly_average or 0, g.currency)} a month)"
    return text + "".join(f" {n}" for n in g.notes)


def _insights_text(o: ins.InsightsOut) -> str:
    if not o.insights:
        return f"No insights for {o.period.label}. " + " ".join(o.notes)
    lines = [f"Insights for {o.period.label} (computed from your recorded transactions):"]
    for i in o.insights:
        lines.append(f"  [{i.severity}] {i.title}\n      {i.summary}\n      How: {i.calculation}. Confidence: {i.confidence}."
                     + (f" Limits: {' '.join(i.limitations)}" if i.limitations else "")
                     + (f"\n      {i.explanation}" if i.explanation else ""))
    return "\n".join(lines) + ("\n" + " ".join(f"Note: {n}" for n in o.notes) if o.notes else "")


def _history_text(o: f.BudgetHistoryOut) -> str:
    lines = [f"{o.budget.display}, last {len(o.periods)} period(s):"]
    for p in o.periods:
        change = "" if p.change_vs_previous_percent is None else f", {p.change_vs_previous_percent:+d}% vs the period before"
        state = " (in progress)" if p.in_progress else (" (before this budget existed)" if p.before_budget else "")
        none = " (no transactions recorded)" if p.transactions_counted == 0 else ""
        lines.append(f"  {p.period_start} to {p.period_end}: spent {fmt(p.spent, o.budget.currency)}, {p.percent_used}% of the limit"
                     f"{' - OVER' if p.over_budget else ''}{change}{state}{none}")
    return "\n".join(lines)


def _report_text(o: f.ReportOut) -> str:
    if not o.currencies:
        return f"No recorded transactions for this {o.period} period ({o.start} to {o.end})."
    lines = [f"{o.period.capitalize()} report, {o.start} to {o.end} (recorded transactions only):"]
    for c in o.currencies:
        change = "" if c.change_percent is None else f" ({c.change_percent:+d}% vs the previous period)"
        lines.append(f"  {c.currency}: spent {fmt(c.expense, c.currency)}{change}, income {fmt(c.income, c.currency)}, net {fmt(c.net, c.currency)}")
        lines += [f"    - {s.category}: {fmt(s.amount, c.currency)} ({s.percent}%)" for s in c.by_category[:5]]
    return "\n".join(lines)


def register(registry: ToolRegistry, svc: FinanceService, categorization: CategorizationService,
             budgets: BudgetService, analytics: AnalyticsService, recurring: RecurringService,
             statements: StatementService, goals: GoalService, insights: InsightsService) -> None:
    F = Intent.FINANCE

    def provenance(ctx: ToolContext) -> dict:
        return {"type": "agent", "conversation_id": str(ctx.conversation_id), "execution_id": str(ctx.execution_id)}

    async def create_expense(ctx: ToolContext, i: f.TransactionIn) -> f.TransactionItem:
        return f.TransactionItem.from_model(await svc.record(ctx.user_id, ctx.timezone, "expense", i, source=provenance(ctx)))

    async def create_income(ctx: ToolContext, i: f.TransactionIn) -> f.TransactionItem:
        return f.TransactionItem.from_model(await svc.record(ctx.user_id, ctx.timezone, "income", i, source=provenance(ctx)))

    async def update_transaction(ctx: ToolContext, i: f.TransactionUpdateIn) -> f.TransactionItem:
        patch = f.TransactionPatch(**i.model_dump(exclude={"transaction"}))
        return f.TransactionItem.from_model(await svc.update_transaction(ctx.user_id, ctx.timezone, i.transaction, patch))

    async def delete_transaction(ctx: ToolContext, i: f.TransactionRefIn) -> f.TransactionDeletedOut:
        tx = await svc.delete_transaction(ctx.user_id, i.transaction)
        return f.TransactionDeletedOut(id=str(tx.id), display=fmt(tx.amount, tx.currency), description=tx.description)

    async def list_transactions(ctx: ToolContext, i: f.TransactionListIn) -> f.TransactionListOut:
        items, total, totals, truncated = await svc.list_transactions(ctx.user_id, i)
        return f.TransactionListOut(items=[f.TransactionItem.from_model(t) for t in items], total=total, totals=totals,
                                    truncated=truncated)

    async def create_budget(ctx: ToolContext, i: f.BudgetIn) -> f.BudgetItem:
        return f.BudgetItem.from_model(await budgets.create(ctx.user_id, ctx.timezone, i))

    async def update_budget(ctx: ToolContext, i: f.BudgetUpdateIn) -> f.BudgetItem:
        return f.BudgetItem.from_model(await budgets.update_by_ref(ctx.user_id, i))

    async def budget_status(ctx: ToolContext, i: f.BudgetStatusIn) -> f.BudgetStatusOut:
        return f.BudgetStatusOut(items=await budgets.status(ctx.user_id, ctx.timezone, i))

    async def budget_history(ctx: ToolContext, i: f.BudgetHistoryIn) -> f.BudgetHistoryOut:
        return await budgets.history(ctx.user_id, ctx.timezone, i)

    async def report(ctx: ToolContext, i: f.ReportIn) -> f.ReportOut:
        return await svc.report(ctx.user_id, ctx.timezone, i)

    async def create_goal(ctx: ToolContext, i: f.SavingsGoalIn) -> f.SavingsItem:
        return goal_view(await goals.create(ctx.user_id, i), local_today(ctx.timezone))

    async def list_goals(ctx: ToolContext, i: f.SavingsListIn) -> f.SavingsListOut:
        today = local_today(ctx.timezone)
        return f.SavingsListOut(items=[goal_view(g, today) for g in await goals.list_goals(ctx.user_id, include_completed=i.include_completed)])

    async def update_goal(ctx: ToolContext, i: f.SavingsGoalUpdateIn) -> f.SavingsItem:
        patch = f.SavingsGoalPatch(**i.model_dump(exclude={"goal"}))
        return goal_view(await goals.update_by_ref(ctx.user_id, i.goal, patch), local_today(ctx.timezone))

    async def add_to_goal(ctx: ToolContext, i: f.ContributionToolIn) -> f.SavingsItem:
        goal, _ = await goals.contribute(ctx.user_id, ctx.timezone, i.goal, f.ContributionIn(amount=i.amount, date=i.date, note=i.note))
        return goal_view(goal, local_today(ctx.timezone))

    async def financial_insights(ctx: ToolContext, i: ins.InsightsIn) -> ins.InsightsOut:
        return await insights.generate(ctx.user_id, ctx.timezone, i)

    async def create_category(ctx: ToolContext, i: cat.CategoryCreateIn) -> cat.CategoryItem:
        created = await categorization.create_category(ctx.user_id, i)
        return cat.CategoryItem(slug=created.slug, name=created.name, kind=created.kind, parent_slug=created.parent_slug, system=False)

    async def list_categories(ctx: ToolContext, i: cat.CategoryListIn) -> cat.CategoryListOut:
        return cat.CategoryListOut(items=await categorization.list_categories(ctx.user_id, i.kind))

    async def spending_summary(ctx: ToolContext, i: an.SummaryIn) -> an.SummaryOut:
        return await analytics.summary(ctx.user_id, ctx.timezone, i)

    async def spending_trends(ctx: ToolContext, i: an.TrendsIn) -> an.TrendsOut:
        return await analytics.trends(ctx.user_id, ctx.timezone, i)

    async def category_breakdown(ctx: ToolContext, i: an.CategoriesIn) -> an.CategoriesOut:
        return await analytics.categories(ctx.user_id, ctx.timezone, i)

    async def detect_recurring(ctx: ToolContext, i: an.RecurringIn) -> an.RecurringOut:
        return await recurring.detect(ctx.user_id, ctx.timezone, i)

    async def list_statements(ctx: ToolContext, i: st.StatementListIn) -> st.StatementListOut:
        items, total = await statements.list_page(ctx.user_id, page=1, page_size=i.limit)
        return st.StatementListOut(items=[st.StatementOut.from_model(x) for x in items], total=total, page=1, page_size=i.limit,
                                   has_more=total > i.limit)

    async def statement_status(ctx: ToolContext, i: st.StatementRefIn) -> st.StatementOut:
        return st.StatementOut.from_model(await statements.resolve(ctx.user_id, i.statement))

    def money(i) -> str:
        return fmt(i.amount, i.currency)

    specs = [
        ToolSpec("finance_create_expense", "CREATE_EXPENSE", F, "Record an expense the user explicitly reports", f.TransactionIn,
                 f.TransactionItem, create_expense, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Recorded expense of {o.display} for {o.category} on {o.date}.",
                 describe=lambda i: f"Record expense of {money(i)}" + (f" for {i.category}" if i.category else (f" ({i.description})" if i.description else ""))),
        ToolSpec("finance_create_income", "CREATE_INCOME", F, "Record income the user explicitly reports", f.TransactionIn,
                 f.TransactionItem, create_income, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Recorded income of {o.display} ({o.category}) on {o.date}.",
                 describe=lambda i: f"Record income of {money(i)} ({i.category})"),
        ToolSpec("finance_update_transaction", "UPDATE_TRANSACTION", F, "Correct a recorded transaction", f.TransactionUpdateIn,
                 f.TransactionItem, update_transaction, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Updated the {o.type}: {o.display} for {o.category} on {o.date}. The previous values are kept in its history.",
                 describe=lambda i: f"Update the transaction matching '{i.transaction}'"),
        ToolSpec("finance_delete_transaction", "DELETE_TRANSACTION", F, "Delete a recorded transaction",
                 f.TransactionRefIn, f.TransactionDeletedOut, delete_transaction, Cat.CONSEQUENTIAL,
                 render=lambda o: f"Deleted the transaction of {o.display}" + (f" ({o.description})." if o.description else "."),
                 describe=lambda i: f"Delete the transaction matching '{i.transaction}'"),
        ToolSpec("finance_list_transactions", "LIST_TRANSACTIONS", F, "List recorded transactions with totals", f.TransactionListIn,
                 f.TransactionListOut, list_transactions, Cat.READ, idempotency="read_only",
                 render=lambda o: ("No matching transactions." if not o.items else
                                   f"{o.total} matching transaction(s); showing {len(o.items)}:\n" + "\n".join(f"  {_tx_line(t)}" for t in o.items)
                                   + "\nTotals: " + "; ".join(f"{t.currency} income {t.income:,.2f}, expense {t.expense:,.2f}" for t in o.totals)
                                   + ("\nNote: there are more records than could be read, so these totals are incomplete." if o.truncated else ""))),
        ToolSpec("finance_create_budget", "CREATE_BUDGET", F, "Create a spending limit (a plan, not a transaction)", f.BudgetIn,
                 f.BudgetItem, create_budget, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Created {o.display}, warning at {', '.join(f'{t}%' for t in o.alert_thresholds)}. "
                 "This is a spending limit, not a recorded expense.",
                 describe=lambda i: f"Create {i.period} {i.category} budget of {money(i)}"),
        ToolSpec("finance_update_budget", "UPDATE_BUDGET", F, "Change a budget's limit, warning levels or switch it on/off",
                 f.BudgetUpdateIn, f.BudgetItem, update_budget, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Updated {o.display}" + ("" if o.active else " (switched off)") + ".",
                 describe=lambda i: f"Update the {i.period} {i.category} budget"
                 + (f" to {i.amount}" + (f" {i.currency}" if i.currency else "") if i.amount else "")),
        ToolSpec("finance_budget_status", "GET_BUDGET_STATUS", F, "Show spending against budgets this period", f.BudgetStatusIn,
                 f.BudgetStatusOut, budget_status, Cat.READ, idempotency="read_only",
                 render=lambda o: ("You have no matching budgets." if not o.items else
                                   "\n".join(_status_line(i) for i in o.items) + "\n" + o.note)),
        ToolSpec("finance_budget_history", "GET_BUDGET_HISTORY", F, "Compare a budget's spending across recent periods",
                 f.BudgetHistoryIn, f.BudgetHistoryOut, budget_history, Cat.READ, idempotency="read_only", render=_history_text),
        ToolSpec("finance_spending_summary", "GET_SPENDING_SUMMARY", F, "Totals for a period: income, expenses, net, savings rate, "
                 "daily average and top categories, optionally for one category or group such as 'food'", an.SummaryIn,
                 an.SummaryOut, spending_summary, Cat.READ, idempotency="read_only", render=_summary_text),
        ToolSpec("finance_spending_trends", "GET_SPENDING_TRENDS", F, "Month-by-month income and spending", an.TrendsIn,
                 an.TrendsOut, spending_trends, Cat.READ, idempotency="read_only", render=_trend_text),
        ToolSpec("finance_category_breakdown", "GET_CATEGORY_BREAKDOWN", F, "Spending or income by category for a period",
                 an.CategoriesIn, an.CategoriesOut, category_breakdown, Cat.READ, idempotency="read_only", render=_breakdown_text),
        ToolSpec("finance_detect_recurring", "DETECT_RECURRING", F, "Find recurring payments in the recorded transactions",
                 an.RecurringIn, an.RecurringOut, detect_recurring, Cat.READ, idempotency="read_only", render=_recurring_text),
        ToolSpec("finance_list_statements", "LIST_STATEMENTS", F, "List uploaded bank statements and their import state",
                 st.StatementListIn, st.StatementListOut, list_statements, Cat.READ, idempotency="read_only",
                 render=lambda o: "You have not uploaded any statements." if not o.items else "Your statements:\n" + "\n".join(
                     f"  - {_statement_text(x)}" for x in o.items)),
        ToolSpec("finance_statement_status", "GET_STATEMENT_STATUS", F, "Show where an uploaded statement is in the review/import process",
                 st.StatementRefIn, st.StatementOut, statement_status, Cat.READ, idempotency="read_only", render=_statement_text),
        ToolSpec("finance_expense_report", "GENERATE_EXPENSE_REPORT", F, "Daily, weekly or monthly spending report", f.ReportIn,
                 f.ReportOut, report, Cat.READ, idempotency="read_only", render=_report_text),
        ToolSpec("finance_create_savings_goal", "CREATE_SAVINGS_GOAL", F, "Create a savings goal (tracking only)", f.SavingsGoalIn,
                 f.SavingsItem, create_goal, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Created savings goal '{o.name}': {fmt(o.saved, o.currency)} of {fmt(o.target, o.currency)} saved ({o.percent}%)."
                 + (f" About {fmt(o.monthly_needed, o.currency)} a month is needed to reach it by {o.target_date}." if o.monthly_needed else ""),
                 describe=lambda i: f"Create savings goal '{i.name}' for {fmt(i.target_amount, i.currency)}"),
        ToolSpec("finance_update_savings_goal", "UPDATE_SAVINGS_GOAL", F, "Change a savings goal's name, target, target date or status",
                 f.SavingsGoalUpdateIn, f.SavingsItem, update_goal, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Updated savings goal. {_goal_text(o)}", describe=lambda i: f"Update the savings goal matching '{i.goal}'"),
        ToolSpec("finance_add_to_savings_goal", "ADD_TO_SAVINGS_GOAL", F, "Record money the user says they set aside for a goal "
                 "(bookkeeping only: nothing is transferred)", f.ContributionToolIn, f.SavingsItem, add_to_goal, Cat.INTERNAL_WRITE,
                 render=lambda o: ("Goal reached! " if o.status == "completed" else "Recorded. ") + _goal_text(o)
                 + " This only records your contribution: no money was moved.",
                 describe=lambda i: f"Record {i.amount} saved toward the goal matching '{i.goal}'"),
        ToolSpec("finance_create_category", "CREATE_CATEGORY", F, "Create a custom category or subcategory", cat.CategoryCreateIn,
                 cat.CategoryItem, create_category, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Created {'subcategory' if o.parent_slug else 'category'} '{o.name}'"
                 + (f" under '{o.parent_slug}'." if o.parent_slug else "."),
                 describe=lambda i: f"Create category '{i.name}'"),
        ToolSpec("finance_list_categories", "LIST_CATEGORIES", F, "List built-in and custom categories", cat.CategoryListIn,
                 cat.CategoryListOut, list_categories, Cat.READ, idempotency="read_only",
                 render=lambda o: "Categories:\n" + "\n".join(
                     f"  - {c.name}" + (f" ({', '.join(s.name for s in c.subcategories)})" if c.subcategories else "")
                     + ("" if c.system else " [custom]") for c in o.items)),
        ToolSpec("finance_list_savings_goals", "LIST_SAVINGS_GOALS", F, "List savings goals and progress", f.SavingsListIn,
                 f.SavingsListOut, list_goals, Cat.READ, idempotency="read_only",
                 render=lambda o: "You have no savings goals." if not o.items else "\n".join(_goal_text(g) for g in o.items)),
        ToolSpec("finance_financial_insights", "GET_FINANCIAL_INSIGHTS", F, "Findings about spending, budgets, recurring payments, "
                 "cash flow and goals, each with its supporting numbers", ins.InsightsIn, ins.InsightsOut, financial_insights, Cat.READ,
                 idempotency="read_only", timeout_seconds=90.0, render=_insights_text),
    ]
    for spec in specs:
        registry.register(spec)
