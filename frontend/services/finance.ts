import { apiJson } from "@/services/api-client";
import type {
  Budget, BudgetHistory, BudgetInput, BudgetPatch, BudgetStatusOut, CategoryBreakdown, CategoryItem, CategoryRule, GoalInput,
  GoalPatch, ImportResult, InsightsOut, PeriodName, ReviewResult, RowStatus, RowsPage, RowUpdate, SavingsGoal, Statement,
  StatementList, Summary, Transaction, TransactionFilters, TransactionInput, TransactionList, TransactionPatch, Trends, TxType,
} from "@/types/finance";

const enc = encodeURIComponent;
const F = "/finance";

// ---------------------------------------------------------------- transactions
export function listTransactions(filters: TransactionFilters = {}, signal?: AbortSignal): Promise<TransactionList> {
  return apiJson<TransactionList>(`${F}/transactions`, { query: { ...filters }, signal });
}
export function createTransaction(kind: TxType, body: TransactionInput): Promise<Transaction> {
  return apiJson<Transaction>(`${F}/transactions`, { method: "POST", query: { kind }, body });
}
export function updateTransaction(id: string, patch: TransactionPatch): Promise<Transaction> {
  return apiJson<Transaction>(`${F}/transactions/${enc(id)}`, { method: "PATCH", body: patch });
}
export function deleteTransaction(id: string): Promise<void> {
  return apiJson<void>(`${F}/transactions/${enc(id)}`, { method: "DELETE" });
}

// ---------------------------------------------------------------- budgets
export function budgetStatus(period: "weekly" | "monthly", includeInactive = false, signal?: AbortSignal): Promise<BudgetStatusOut> {
  return apiJson<BudgetStatusOut>(`${F}/budgets`, { query: { period, include_inactive: includeInactive }, signal });
}
export function createBudget(body: BudgetInput): Promise<Budget> {
  return apiJson<Budget>(`${F}/budgets`, { method: "POST", body });
}
export function updateBudget(id: string, patch: BudgetPatch): Promise<Budget> {
  return apiJson<Budget>(`${F}/budgets/${enc(id)}`, { method: "PATCH", body: patch });
}
export function budgetHistory(id: string, periods = 6, signal?: AbortSignal): Promise<BudgetHistory> {
  return apiJson<BudgetHistory>(`${F}/budgets/${enc(id)}/history`, { query: { periods }, signal });
}

// ---------------------------------------------------------------- analytics
export function getSummary(period: PeriodName, signal?: AbortSignal): Promise<Summary> {
  return apiJson<Summary>(`${F}/analytics/summary`, { query: { period }, signal });
}
export function getTrends(months = 6, signal?: AbortSignal): Promise<Trends> {
  return apiJson<Trends>(`${F}/analytics/trends`, { query: { months }, signal });
}
export function getCategoryBreakdown(period: PeriodName, type: TxType = "expense", signal?: AbortSignal): Promise<CategoryBreakdown> {
  return apiJson<CategoryBreakdown>(`${F}/analytics/categories`, { query: { period, type }, signal });
}
export function getInsights(period: "month" | "last_month", explain: boolean, includeDismissed = false, signal?: AbortSignal): Promise<InsightsOut> {
  return apiJson<InsightsOut>(`${F}/analytics/insights`, { query: { period, explain, include_dismissed: includeDismissed }, signal });
}
export function dismissInsight(id: string): Promise<void> {
  return apiJson<void>(`${F}/analytics/insights/${enc(id)}/dismiss`, { method: "POST" });
}

// ---------------------------------------------------------------- goals
export function listGoals(includeCompleted = false, signal?: AbortSignal): Promise<{ items: SavingsGoal[]; note: string }> {
  return apiJson(`${F}/goals`, { query: { include_completed: includeCompleted }, signal });
}
export function createGoal(body: GoalInput): Promise<SavingsGoal> {
  return apiJson<SavingsGoal>(`${F}/goals`, { method: "POST", body });
}
export function updateGoal(id: string, patch: GoalPatch): Promise<SavingsGoal> {
  return apiJson<SavingsGoal>(`${F}/goals/${enc(id)}`, { method: "PATCH", body: patch });
}
export function addContribution(id: string, body: { amount: string; date?: string; note?: string }): Promise<SavingsGoal> {
  return apiJson<SavingsGoal>(`${F}/goals/${enc(id)}/contributions`, { method: "POST", body });
}

// ---------------------------------------------------------------- categories
export function listCategories(signal?: AbortSignal): Promise<{ items: CategoryItem[] }> {
  return apiJson(`${F}/categories`, { signal });
}
export function createCategory(body: { name: string; kind: "expense" | "income" | "both"; parent?: string }): Promise<CategoryItem> {
  return apiJson<CategoryItem>(`${F}/categories`, { method: "POST", body });
}
export function renameCategory(slug: string, name: string): Promise<CategoryItem> {
  return apiJson<CategoryItem>(`${F}/categories/${enc(slug)}`, { method: "PATCH", body: { name } });
}
export function deleteCategory(slug: string): Promise<void> {
  return apiJson<void>(`${F}/categories/${enc(slug)}`, { method: "DELETE" });
}
export function listRules(signal?: AbortSignal): Promise<{ items: CategoryRule[] }> {
  return apiJson(`${F}/categories/rules`, { signal });
}
export function deleteRule(id: string): Promise<void> {
  return apiJson<void>(`${F}/categories/rules/${enc(id)}`, { method: "DELETE" });
}

// ---------------------------------------------------------------- statements
export function uploadStatement(file: File, currency: string): Promise<Statement> {
  const body = new FormData();
  body.set("file", file);
  body.set("currency", currency);
  return apiJson<Statement>(`${F}/statements`, { method: "POST", body });
}
export function listStatements(signal?: AbortSignal): Promise<StatementList> {
  return apiJson<StatementList>(`${F}/statements`, { query: { page_size: 50 }, signal });
}
export function getStatement(id: string, signal?: AbortSignal): Promise<Statement> {
  return apiJson<Statement>(`${F}/statements/${enc(id)}`, { signal });
}
export function statementRows(id: string, opts: { status?: RowStatus; page?: number; page_size?: number } = {}, signal?: AbortSignal): Promise<RowsPage> {
  return apiJson<RowsPage>(`${F}/statements/${enc(id)}/rows`, { query: { page_size: 50, ...opts }, signal });
}
export function extractStatement(id: string): Promise<Statement> {
  return apiJson<Statement>(`${F}/statements/${enc(id)}/extract`, { method: "POST" });
}
export function reviewStatement(id: string, body: { updates?: RowUpdate[]; approve_all_valid?: boolean }): Promise<ReviewResult> {
  return apiJson<ReviewResult>(`${F}/statements/${enc(id)}/review`, { method: "POST", body: { updates: [], approve_all_valid: false, ...body } });
}
export function importStatement(id: string): Promise<ImportResult> {
  return apiJson<ImportResult>(`${F}/statements/${enc(id)}/import`, { method: "POST" });
}
export function rollbackStatement(id: string): Promise<{ statement: Statement; rolled_back: number }> {
  return apiJson(`${F}/statements/${enc(id)}/rollback`, { method: "POST" });
}
export function deleteStatement(id: string): Promise<void> {
  return apiJson<void>(`${F}/statements/${enc(id)}`, { method: "DELETE" });
}
