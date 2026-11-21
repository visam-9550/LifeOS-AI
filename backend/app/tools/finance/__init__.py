"""Finance tools: thin adapters from the framework to FinanceService. Results state what was recorded, never estimates."""
from app.schemas import categories as cat
from app.schemas import finance as f
from app.schemas.execution import PermissionCategory as Cat
from app.schemas.intent import Intent
from app.services.budget_service import BudgetService
from app.services.categorization_service import CategorizationService
from app.services.finance_service import FinanceService
from app.tools.registry import ToolContext, ToolRegistry, ToolSpec
from app.utils.money import fmt


def _tx_line(o: f.TransactionItem) -> str:
    return f"{o.date}  {o.type}  {o.display}  {o.category}" + (f"  ({o.description})" if o.description else "")


def _status_line(i: f.BudgetStatusItem) -> str:
    flag = " - OVER BUDGET" if i.over_budget else ""
    none = " (no transactions recorded in this period yet)" if i.transactions_counted == 0 else ""
    text = (f"{i.budget.category} ({i.period_start} to {i.period_end}): spent {fmt(i.spent, i.budget.currency)} of "
            f"{fmt(i.budget.limit, i.budget.currency)} ({i.percent_used}%), remaining {fmt(i.remaining, i.budget.currency)}{flag}{none}")
    extra = "".join(f"\n  ! {w}" for w in i.warnings) + ("\n  Note: more transactions exist than could be read, so spent is at least this much." if i.truncated else "")
    return text + extra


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
             budgets: BudgetService) -> None:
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
        return f.SavingsItem.from_model(await svc.create_savings_goal(ctx.user_id, i))

    async def list_goals(ctx: ToolContext, i: f.SavingsListIn) -> f.SavingsListOut:
        return f.SavingsListOut(items=[f.SavingsItem.from_model(g) for g in await svc.list_savings_goals(ctx.user_id)])

    async def create_category(ctx: ToolContext, i: cat.CategoryCreateIn) -> cat.CategoryItem:
        created = await categorization.create_category(ctx.user_id, i)
        return cat.CategoryItem(slug=created.slug, name=created.name, kind=created.kind, parent_slug=created.parent_slug, system=False)

    async def list_categories(ctx: ToolContext, i: cat.CategoryListIn) -> cat.CategoryListOut:
        return cat.CategoryListOut(items=await categorization.list_categories(ctx.user_id, i.kind))

    def money(i) -> str:
        return fmt(i.amount, i.currency)

    specs = [
        ToolSpec("finance_create_expense", "CREATE_EXPENSE", F, "Record an expense the user explicitly reports", f.TransactionIn,
                 f.TransactionItem, create_expense, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Recorded expense of {o.display} for {o.category} on {o.date}.",
                 describe=lambda i: f"Record expense of {money(i)} for {i.category}"),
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
        ToolSpec("finance_expense_report", "GENERATE_EXPENSE_REPORT", F, "Daily, weekly or monthly spending report", f.ReportIn,
                 f.ReportOut, report, Cat.READ, idempotency="read_only", render=_report_text),
        ToolSpec("finance_create_savings_goal", "CREATE_SAVINGS_GOAL", F, "Create a savings goal", f.SavingsGoalIn,
                 f.SavingsItem, create_goal, Cat.INTERNAL_WRITE,
                 render=lambda o: f"Created savings goal '{o.name}': {fmt(o.saved, o.currency)} of {fmt(o.target, o.currency)} saved ({o.percent}%).",
                 describe=lambda i: f"Create savings goal '{i.name}' for {fmt(i.target_amount, i.currency)}"),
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
                 render=lambda o: "You have no savings goals." if not o.items else "\n".join(
                     f"{g.name}: {fmt(g.saved, g.currency)} of {fmt(g.target, g.currency)} ({g.percent}%), remaining {fmt(g.remaining, g.currency)}"
                     for g in o.items)),
    ]
    for spec in specs:
        registry.register(spec)
