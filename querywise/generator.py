from __future__ import annotations

import re
from dataclasses import dataclass

from querywise.models import RetrievedKnowledge, RetrievedMemory, SchemaSummary


@dataclass(frozen=True)
class SQLDraft:
    sql: str
    explanation: str


class HeuristicSQLGenerator:
    """Deterministic Text-to-SQL planner used when no external LLM is configured.

    The class is intentionally small and swappable: a real LLM client can implement
    the same methods and keep the surrounding agent, validator, and memory loop.
    """

    def generate(
        self,
        question: str,
        schema: SchemaSummary,
        memories: list[RetrievedMemory] | None = None,
    ) -> SQLDraft:
        normalized = question.lower()
        high_confidence_memory = self._memory_match(memories or [])
        if high_confidence_memory:
            return SQLDraft(
                sql=high_confidence_memory.sql,
                explanation=(
                    "Reused a highly similar successful query from memory and "
                    "will validate it against the current schema."
                ),
            )

        if self._has_tables(schema, "transactions", "merchants"):
            draft = self._finance_sql(normalized)
            if draft:
                return draft

        if self._has_tables(schema, "courses", "enrollments"):
            draft = self._university_sql(normalized)
            if draft:
                return draft

        if self._has_tables(schema, "customers", "subscriptions", "invoices"):
            draft = self._saas_sql(normalized)
            if draft:
                return draft

        first_table = schema.tables[0].name if schema.tables else ""
        if not first_table:
            raise ValueError("The database has no user tables to query.")
        return SQLDraft(
            sql=f'SELECT * FROM "{first_table}" LIMIT 20',
            explanation=(
                "No specialized pattern matched, so I selected sample rows from "
                f"{first_table} as a safe exploratory query."
            ),
        )

    def revise_with_knowledge(
        self,
        question: str,
        sql: str,
        knowledge: list[RetrievedKnowledge],
    ) -> SQLDraft:
        revised = sql
        notes: list[str] = []
        for item in knowledge:
            text = item.knowledge.lower()
            if "transactions.category" in text and "merchants.type" in text:
                revised = _replace_identifier(revised, "m.type", "t.category")
                revised = _replace_identifier(revised, "merchants.type", "transactions.category")
                revised = revised.replace("merchant_type", "category")
                notes.append(item.knowledge)

        if revised == sql:
            return SQLDraft(
                sql=sql,
                explanation="Retrieved knowledge was reviewed, but no automatic rewrite rule applied.",
            )
        return SQLDraft(
            sql=revised,
            explanation=(
                "Revised the first draft using retrieved tribal knowledge: "
                + " ".join(notes)
            ),
        )

    def repair(
        self,
        question: str,
        sql: str,
        error: str,
        schema: SchemaSummary,
    ) -> SQLDraft | None:
        normalized_error = error.lower()
        if "unknown column" in normalized_error and "category" in question.lower():
            repaired = _replace_identifier(sql, "m.category", "t.category")
            repaired = _replace_identifier(repaired, "merchants.category", "transactions.category")
            repaired = _replace_identifier(repaired, "m.type", "t.category")
            repaired = repaired.replace("merchant_type", "category")
            if repaired != sql:
                return SQLDraft(
                    sql=repaired,
                    explanation=(
                        "The original SQL referenced the wrong category column; "
                        "I repaired it to use transactions.category."
                    ),
                )
        if "syntax" in normalized_error or "parse error" in normalized_error:
            return self.generate(question, schema, memories=[])
        return None

    def _finance_sql(self, question: str) -> SQLDraft | None:
        if "growth" in question and "month" in question and "categor" in question:
            return SQLDraft(
                sql="""
WITH monthly_spend AS (
  SELECT
    strftime('%Y-%m', t.transaction_date) AS month,
    t.category AS category,
    ROUND(SUM(ABS(t.amount)), 2) AS spend
  FROM transactions t
  WHERE t.amount < 0
  GROUP BY month, t.category
),
with_growth AS (
  SELECT
    month,
    category,
    spend,
    ROUND(
      spend - LAG(spend) OVER (PARTITION BY category ORDER BY month),
      2
    ) AS month_over_month_growth
  FROM monthly_spend
)
SELECT month, category, spend, month_over_month_growth
FROM with_growth
WHERE month_over_month_growth IS NOT NULL
ORDER BY month_over_month_growth DESC
LIMIT 10
""".strip(),
                explanation=(
                    "Grouped negative transaction amounts by month and category, "
                    "then used LAG to compute month-over-month spending growth."
                ),
            )

        if "top" in question and "merchant" in question and _mentions_spend(question):
            limit = _extract_limit(question, default=10)
            return SQLDraft(
                sql=f"""
SELECT
  m.name AS merchant,
  ROUND(SUM(ABS(t.amount)), 2) AS total_spend,
  COUNT(*) AS transaction_count
FROM transactions t
JOIN merchants m ON m.id = t.merchant_id
WHERE t.amount < 0
GROUP BY m.name
ORDER BY total_spend DESC
LIMIT {limit}
""".strip(),
                explanation=(
                    "Joined transactions to merchants, treated negative amounts "
                    "as spending, and ranked merchants by total absolute spend."
                ),
            )

        if "merchant" in question and "categor" in question and _mentions_spend(question):
            return SQLDraft(
                sql="""
SELECT
  m.type AS merchant_type,
  ROUND(SUM(ABS(t.amount)), 2) AS total_spend
FROM transactions t
JOIN merchants m ON m.id = t.merchant_id
WHERE t.amount < 0
GROUP BY m.type
ORDER BY total_spend DESC
""".strip(),
                explanation=(
                    "First draft groups spending by merchant type. The memory "
                    "layer may revise this if database-specific knowledge says "
                    "category analysis should use a different column."
                ),
            )

        if "budget" in question and ("actual" in question or "spend" in question):
            return SQLDraft(
                sql="""
SELECT
  b.month,
  b.category,
  b.amount AS budget_amount,
  ROUND(COALESCE(SUM(ABS(t.amount)), 0), 2) AS actual_spend,
  ROUND(b.amount - COALESCE(SUM(ABS(t.amount)), 0), 2) AS remaining_budget
FROM budgets b
LEFT JOIN transactions t
  ON t.category = b.category
 AND strftime('%Y-%m', t.transaction_date) = b.month
 AND t.amount < 0
GROUP BY b.month, b.category, b.amount
ORDER BY b.month, b.category
""".strip(),
                explanation=(
                    "Compared monthly budget rows to matching negative "
                    "transactions by category and month."
                ),
            )

        if "account" in question and ("balance" in question or "spend" in question):
            return SQLDraft(
                sql="""
SELECT
  a.name AS account,
  ROUND(SUM(t.amount), 2) AS net_flow,
  COUNT(*) AS transaction_count
FROM accounts a
JOIN transactions t ON t.account_id = a.id
GROUP BY a.name
ORDER BY net_flow DESC
""".strip(),
                explanation="Aggregated transaction amounts by account to estimate net flow.",
            )
        return None

    def _university_sql(self, question: str) -> SQLDraft | None:
        if "average" in question and "enrollment" in question:
            return SQLDraft(
                sql="""
SELECT
  c.code AS course_code,
  c.title AS course_title,
  ROUND(AVG(e.enrolled_students), 2) AS average_enrollment
FROM courses c
JOIN enrollments e ON e.course_id = c.id
GROUP BY c.id, c.code, c.title
ORDER BY average_enrollment DESC
LIMIT 10
""".strip(),
                explanation="Computed average enrollment per course and ranked classes descending.",
            )
        return None

    def _saas_sql(self, question: str) -> SQLDraft | None:
        if "revenue" in question and ("month" in question or "mrr" in question):
            return SQLDraft(
                sql="""
SELECT
  strftime('%Y-%m', paid_at) AS month,
  ROUND(SUM(amount), 2) AS revenue
FROM payments
WHERE status = 'paid'
GROUP BY month
ORDER BY month
""".strip(),
                explanation="Summed paid invoice/payment amounts by month.",
            )
        return None

    def _has_tables(self, schema: SchemaSummary, *tables: str) -> bool:
        names = schema.table_names()
        return all(table in names for table in tables)

    def _memory_match(self, memories: list[RetrievedMemory]) -> RetrievedMemory | None:
        if not memories:
            return None
        best = memories[0]
        if best.score >= 0.65:
            return best
        return None


def _extract_limit(question: str, default: int) -> int:
    match = re.search(r"\btop\s+(\d+)\b", question)
    if not match:
        return default
    return max(1, min(int(match.group(1)), 100))


def _mentions_spend(question: str) -> bool:
    return any(token in question for token in ("spend", "spending", "spent", "expense"))


def _replace_identifier(sql: str, old: str, new: str) -> str:
    return re.sub(rf"(?<![A-Za-z0-9_]){re.escape(old)}(?![A-Za-z0-9_])", new, sql)
