from __future__ import annotations

import pytest

from querywise.agent import QueryWiseAgent
from querywise.memory import MemoryStore
from querywise.sample_data import create_sample_finance_db
from querywise.schema import SchemaExplorer
from querywise.validator import SQLValidator


@pytest.fixture()
def finance_db(tmp_path):
    return create_sample_finance_db(tmp_path / "finance.sqlite")


@pytest.fixture()
def memory(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite")
    store.seed_default_knowledge()
    return store


def test_schema_explorer_reads_tables_columns_and_samples(finance_db):
    summary = SchemaExplorer(finance_db).explore()

    assert {"transactions", "merchants", "budgets"}.issubset(summary.table_names())
    columns = summary.columns_by_table()
    assert {"amount", "category", "merchant_id"}.issubset(columns["transactions"])
    transaction_table = next(table for table in summary.tables if table.name == "transactions")
    assert transaction_table.foreign_keys
    assert transaction_table.sample_rows


def test_validator_blocks_destructive_sql(finance_db):
    summary = SchemaExplorer(finance_db).explore()
    result = SQLValidator().validate("DELETE FROM transactions", summary)

    assert not result.ok
    assert any("blocked" in error for error in result.errors)


def test_validator_catches_unknown_columns(finance_db):
    summary = SchemaExplorer(finance_db).explore()
    result = SQLValidator().validate(
        "SELECT t.fake_column FROM transactions t",
        summary,
    )

    assert not result.ok
    assert "Unknown column referenced: transactions.fake_column" in result.errors


def test_agent_answers_top_merchant_question(finance_db, memory):
    agent = QueryWiseAgent(memory_store=memory)

    result = agent.answer(
        "Show my top 10 merchants by total spend.",
        finance_db,
        persist_memory=False,
    )

    assert result.sql.startswith("SELECT")
    assert result.columns == ["merchant", "total_spend", "transaction_count"]
    assert result.rows[0]["merchant"] == "City Power"
    assert result.rows[0]["total_spend"] == pytest.approx(377.3)
    assert not result.repaired


def test_tribal_knowledge_revises_merchant_category_sql(finance_db, memory):
    agent = QueryWiseAgent(memory_store=memory)

    baseline = agent.answer(
        "Show spending by merchant category.",
        finance_db,
        use_memory=False,
        persist_memory=False,
    )
    memory_augmented = agent.answer(
        "Show spending by merchant category.",
        finance_db,
        use_memory=True,
        persist_memory=False,
    )

    assert "m.type" in baseline.sql
    assert "t.category" in memory_augmented.sql
    assert memory_augmented.used_knowledge
    assert memory_augmented.rows != baseline.rows
    assert memory_augmented.rows[0]["category"] == "Utilities"
