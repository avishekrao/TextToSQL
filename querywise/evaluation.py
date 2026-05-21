from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from querywise.agent import QueryWiseAgent
from querywise.memory import MemoryStore
from querywise.sample_data import create_sample_finance_db
from querywise.validator import execute_readonly


@dataclass(frozen=True)
class BenchmarkCase:
    question: str
    expected_sql: str


@dataclass(frozen=True)
class EvaluationReport:
    total: int
    execution_accuracy: float
    sql_validity: float
    repair_success_rate: float
    average_agent_steps: float
    memory_hit_rate: float


def build_finance_benchmark() -> list[BenchmarkCase]:
    """Return a 50-question finance benchmark built from paraphrase clusters."""

    top_merchant_sql = """
SELECT
  m.name AS merchant,
  ROUND(SUM(ABS(t.amount)), 2) AS total_spend,
  COUNT(*) AS transaction_count
FROM transactions t
JOIN merchants m ON m.id = t.merchant_id
WHERE t.amount < 0
GROUP BY m.name
ORDER BY total_spend DESC
LIMIT 10
""".strip()
    category_spend_sql = """
SELECT
  t.category AS category,
  ROUND(SUM(ABS(t.amount)), 2) AS total_spend
FROM transactions t
JOIN merchants m ON m.id = t.merchant_id
WHERE t.amount < 0
GROUP BY t.category
ORDER BY total_spend DESC
""".strip()
    growth_sql = """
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
""".strip()
    budget_sql = """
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
""".strip()

    clusters = [
        (
            top_merchant_sql,
            [
                "Show my top 10 merchants by total spend.",
                "Which merchants did I spend the most money with?",
                "Rank merchants by spending.",
                "Top merchants by expense amount.",
                "Where did I spend the most across merchants?",
                "List the biggest merchant spend totals.",
                "Give me merchant spending leaders.",
                "What are my highest spend merchants?",
                "Top ten merchants by total spent.",
                "Summarize spend by merchant and rank it.",
                "Which merchants have the largest spending volume?",
                "Show merchant totals for spending.",
                "Find my most expensive merchants.",
            ],
        ),
        (
            category_spend_sql,
            [
                "Show spending by merchant category.",
                "Which merchant categories have the highest spend?",
                "Break down spend for merchant category analysis.",
                "Rank merchant categories by total spending.",
                "For merchant category analysis, where is spend highest?",
                "Summarize expenses by merchant category.",
                "What categories explain merchant spending?",
                "Group my merchant spending by category.",
                "Show total spend for each merchant category.",
                "Which category has the most merchant spend?",
                "Analyze spend by merchant category.",
                "Give me expense totals by merchant category.",
            ],
        ),
        (
            growth_sql,
            [
                "Which categories had the highest spending growth month over month?",
                "Show month over month spending growth by category.",
                "Where did category spend increase the most month to month?",
                "Find the largest monthly growth in category spending.",
                "Rank categories by month over month spending growth.",
                "Which spending categories are accelerating fastest?",
                "Show category MoM growth for spending.",
                "What categories had the biggest spend jump by month?",
                "Compare monthly category spending growth.",
                "Give me top month-over-month expense growth by category.",
                "Which categories grew most versus the prior month?",
                "Show the fastest growing monthly spend categories.",
                "Find category spend increases month over month.",
            ],
        ),
        (
            budget_sql,
            [
                "Compare actual spend to budget.",
                "Show budget remaining by month and category.",
                "How much budget is left after actual spending?",
                "Compare monthly category budgets with expenses.",
                "Which budget categories have the most remaining money?",
                "Show actuals versus budget by category.",
                "Summarize budget performance by month.",
                "How does spend compare to budgets?",
                "List budget amount, actual spend, and remaining budget.",
                "Show category budget tracking.",
                "Where am I under budget by month?",
                "Calculate remaining budget after spending.",
            ],
        ),
    ]

    cases: list[BenchmarkCase] = []
    for expected_sql, questions in clusters:
        for question in questions:
            cases.append(BenchmarkCase(question=question, expected_sql=expected_sql))
    return cases[:50]


def evaluate_agent(
    database_path: str | Path,
    memory_path: str | Path,
    cases: list[BenchmarkCase] | None = None,
    use_memory: bool = True,
) -> EvaluationReport:
    cases = cases or build_finance_benchmark()
    memory_store = MemoryStore(memory_path)
    memory_store.seed_default_knowledge()
    agent = QueryWiseAgent(memory_store=memory_store)

    correct_results = 0
    valid_sql = 0
    repaired_count = 0
    memory_hits = 0
    step_counts: list[int] = []

    for case in cases:
        expected_columns, expected_rows, _ = execute_readonly(
            str(database_path),
            case.expected_sql,
            max_rows=100,
        )
        try:
            result = agent.answer(
                question=case.question,
                database_path=database_path,
                use_memory=use_memory,
                persist_memory=False,
            )
        except Exception:
            step_counts.append(0)
            continue

        valid_sql += 1
        repaired_count += int(result.repaired)
        memory_hits += int(bool(result.used_memories or result.used_knowledge))
        step_counts.append(len(result.agent_steps))
        if result.columns == expected_columns and result.rows == expected_rows:
            correct_results += 1

    total = len(cases)
    return EvaluationReport(
        total=total,
        execution_accuracy=correct_results / total,
        sql_validity=valid_sql / total,
        repair_success_rate=repaired_count / total,
        average_agent_steps=mean(step_counts) if step_counts else 0.0,
        memory_hit_rate=memory_hits / total,
    )


def main() -> None:
    data_dir = Path("data")
    db_path = data_dir / "sample_finance.sqlite"
    memory_path = data_dir / "eval_memory.sqlite"
    create_sample_finance_db(db_path)

    baseline = evaluate_agent(db_path, memory_path, use_memory=False)
    memory_augmented = evaluate_agent(db_path, memory_path, use_memory=True)
    print("Baseline:", baseline)
    print("Memory-augmented:", memory_augmented)


if __name__ == "__main__":
    main()
