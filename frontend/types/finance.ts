// Mirrors backend/app/schemas/{finance,analytics,categories,statements,insights}.py.
// Money is always a decimal STRING with two places ("1234.50"): the UI only displays it, it never does authoritative sums.

export type TxType = "income" | "expense";
export type TxStatus = "posted" | "pending";

export interface Transaction {
  id: string;
  type: TxType;
  amount: string;
  currency: string;
  category: string;
  subcategory: string | null;
  category_source: string;
  category_confidence: number;
  category_recognized: boolean;
  description: string | null;
  notes: string | null;
  date: string;
  status: TxStatus;
  display: string;
}

export interface CurrencyTotals { currency: string; income: string; expense: string }
export interface TransactionList { items: Transaction[]; total: number; totals: CurrencyTotals[]; truncated: boolean }

export interface TransactionInput {
  amount: string;
  currency: string;
  category?: string;
  subcategory?: string;
  description?: string;
  notes?: string;
  date?: string;
  status?: TxStatus;
  allow_duplicate?: boolean;
}
export type TransactionPatch = Partial<Omit<TransactionInput, "allow_duplicate">>;

export interface TransactionFilters {
  type?: TxType | "all";
  category?: string;
  q?: string;
  status?: TxStatus;
  min_amount?: string;
  max_amount?: string;
  from_date?: string;
  to_date?: string;
  limit?: number;
}

// ---------------------------------------------------------------- budgets
export interface Budget {
  id: string;
  category: string;
  period: "weekly" | "monthly";
  currency: string;
  limit: string;
  alert_thresholds: number[];
  active: boolean;
  display: string;
}
export interface BudgetStatus {
  budget: Budget;
  spent: string;
  remaining: string;
  percent_used: number;
  over_budget: boolean;
  alert_level: "ok" | "warning" | "over";
  crossed_thresholds: number[];
  warnings: string[];
  transactions_counted: number;
  truncated: boolean;
  period_start: string;
  period_end: string;
}
export interface BudgetStatusOut { items: BudgetStatus[]; note: string }
export interface BudgetPeriod {
  period_start: string;
  period_end: string;
  spent: string;
  limit: string;
  percent_used: number;
  over_budget: boolean;
  transactions_counted: number;
  in_progress: boolean;
  before_budget: boolean;
  change_vs_previous_percent: number | null;
}
export interface BudgetHistory { budget: Budget; periods: BudgetPeriod[]; truncated: boolean; note: string }
export interface BudgetInput { category: string; amount: string; currency: string; period: "weekly" | "monthly"; alert_thresholds?: number[] }
export interface BudgetPatch { amount?: string; alert_thresholds?: number[]; active?: boolean }

// ---------------------------------------------------------------- analytics
export type PeriodName = "today" | "week" | "month" | "last_week" | "last_month" | "year" | "last_year";
export interface PeriodInfo { kind: string; label: string; start: string; end: string; in_progress: boolean; elapsed_days: number; total_days: number }
export interface Coverage {
  has_data: boolean;
  transactions: number;
  first_date: string | null;
  last_date: string | null;
  earliest_record: string | null;
  starts_before_first_record: boolean;
  pending_excluded: number;
  truncated: boolean;
}
export interface CategoryAmount { category: string; amount: string; percent: number; transactions: number }
export interface Comparison {
  basis: "full_period" | "same_elapsed_days";
  previous_start: string;
  previous_end: string;
  income: string;
  expense: string;
  expense_change_percent: number | null;
  income_change_percent: number | null;
}
export interface CurrencySummary {
  currency: string;
  income: string;
  expense: string;
  net: string;
  savings_rate_percent: string | null;
  average_daily_expense: string;
  transactions: number;
  top_categories: CategoryAmount[];
  comparison: Comparison | null;
}
export interface Summary { period: PeriodInfo; included_categories: string[] | null; currencies: CurrencySummary[]; coverage: Coverage; notes: string[] }
export interface TrendPoint {
  month: string;
  start: string;
  end: string;
  income: string;
  expense: string;
  net: string;
  transactions: number;
  in_progress: boolean;
  expense_change_percent: number | null;
}
export interface CurrencyTrend { currency: string; points: TrendPoint[]; highest_expense_month: string | null }
export interface Trends { months: number; currencies: CurrencyTrend[]; coverage: Coverage; notes: string[] }
export interface CategoryRow {
  category: string;
  amount: string;
  percent: number;
  transactions: number;
  subcategories: { subcategory: string; amount: string; percent: number }[];
}
export interface CategoryBreakdown {
  period: PeriodInfo;
  type: string;
  currencies: { currency: string; total: string; rows: CategoryRow[] }[];
  coverage: Coverage;
  notes: string[];
}

// ---------------------------------------------------------------- goals
export interface SavingsGoal {
  id: string;
  name: string;
  currency: string;
  target: string;
  saved: string;
  remaining: string;
  percent: number;
  target_date: string | null;
  status: "active" | "completed" | "cancelled";
  contributions: number;
  days_left: number | null;
  overdue: boolean;
  monthly_needed: string | null;
  recent_monthly_average: string | null;
  on_track: boolean | null;
  notes: string[];
}
export interface GoalInput { name: string; target_amount: string; currency: string; target_date?: string; saved_amount?: string }
export interface GoalPatch {
  name?: string;
  target_amount?: string;
  target_date?: string;
  clear_target_date?: boolean;
  status?: SavingsGoal["status"];
}

// ---------------------------------------------------------------- categories
export interface SubcategoryItem { slug: string; name: string; system: boolean }
export interface CategoryItem {
  slug: string;
  name: string;
  kind: "expense" | "income" | "both";
  parent_slug: string | null;
  system: boolean;
  subcategories: SubcategoryItem[];
}
export interface CategoryRule { id: string; pattern: string; category: string; subcategory: string | null; hits: number }

// ---------------------------------------------------------------- statements
export type StatementStatus = "uploaded" | "extracted" | "in_review" | "importing" | "imported" | "import_failed" | "rolled_back" | "failed";
export type RowStatus = "pending" | "invalid" | "duplicate" | "approved" | "rejected" | "imported" | "rolled_back";
export interface RowCounts {
  total: number;
  pending: number;
  invalid: number;
  duplicate: number;
  approved: number;
  rejected: number;
  imported: number;
  rolled_back: number;
  needs_category: number;
}
export interface Statement {
  id: string;
  filename: string;
  format: string;
  size_bytes: number;
  currency: string;
  status: StatementStatus;
  row_counts: RowCounts;
  warnings: string[];
  error: string | null;
  created_at: string;
  updated_at: string;
}
export interface StatementList { items: Statement[]; total: number; page: number; page_size: number; has_more: boolean }
export interface StatementRow {
  index: number;
  date: string | null;
  description: string;
  amount: string | null;
  type: TxType | null;
  balance: string | null;
  currency: string;
  category: string | null;
  subcategory: string | null;
  category_source: string | null;
  category_confidence: number | null;
  status: RowStatus;
  duplicate_of: string[];
  issues: string[];
  edited: boolean;
  transaction_id: string | null;
}
export interface RowsPage { items: StatementRow[]; total: number; page: number; page_size: number; has_more: boolean }
export interface RowUpdate {
  index: number;
  action?: "approve" | "reject" | "reset";
  date?: string;
  description?: string;
  amount?: string;
  type?: TxType;
  category?: string;
  subcategory?: string;
}
export interface ReviewResult { statement: Statement; applied: number; errors: { index: number; message: string }[] }
export interface ImportResult {
  statement: Statement;
  imported: number;
  already_imported: number;
  skipped: Record<string, number>;
  failed: number;
}

// ---------------------------------------------------------------- insights
export interface Insight {
  id: string;
  type: string;
  severity: "info" | "notice" | "warning";
  title: string;
  summary: string;
  period: { label: string; start: string; end: string };
  currency: string | null;
  supporting_data: Record<string, unknown>;
  calculation: string;
  limitations: string[];
  confidence: "high" | "medium" | "low";
  explanation: string | null;
  explanation_source: "deterministic" | "llm";
  dismissed: boolean;
}
export interface InsightsOut { period: { label: string; start: string; end: string }; insights: Insight[]; notes: string[] }
