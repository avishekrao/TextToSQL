from __future__ import annotations

from querywise.evaluation import build_finance_benchmark, evaluate_agent
from querywise.sample_data import create_sample_finance_db


def test_finance_benchmark_contains_50_cases():
    cases = build_finance_benchmark()

    assert len(cases) == 50
    assert any("month over month" in case.question.lower() for case in cases)


def test_evaluation_reports_memory_hits(tmp_path):
    db_path = create_sample_finance_db(tmp_path / "finance.sqlite")
    memory_path = tmp_path / "memory.sqlite"

    report = evaluate_agent(
        db_path,
        memory_path,
        cases=build_finance_benchmark()[:4],
        use_memory=True,
    )

    assert report.total == 4
    assert report.sql_validity == 1.0
    assert report.average_agent_steps > 0
