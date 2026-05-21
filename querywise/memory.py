from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Iterable

from querywise.models import ParsedSQL, RetrievedKnowledge, RetrievedMemory


TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


class MemoryStore:
    """SQLite-backed memory store for query examples and tribal knowledge."""

    def __init__(self, path: str | Path = "querywise_memory.sqlite"):
        self.path = Path(path)
        self.initialize()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS query_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    sql TEXT NOT NULL,
                    schema_elements_json TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS corrections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    original_sql TEXT NOT NULL,
                    fixed_sql TEXT NOT NULL,
                    error TEXT NOT NULL,
                    lesson TEXT NOT NULL,
                    schema_elements_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tribal_knowledge (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    knowledge TEXT NOT NULL,
                    tables_json TEXT NOT NULL,
                    columns_json TEXT NOT NULL,
                    operations_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    def seed_default_knowledge(self) -> None:
        self.add_tribal_knowledge(
            title="Finance category lives on transactions",
            knowledge=(
                "For merchant category analysis, use transactions.category, "
                "not merchants.type."
            ),
            tables=["transactions"],
            columns=["category", "merchant_id"],
            operations=["GROUP BY", "WHERE", "AGGREGATE"],
            skip_if_exists=True,
        )

    def add_query_memory(
        self,
        question: str,
        sql: str,
        schema_elements: dict[str, list[str]],
        notes: str = "",
    ) -> int:
        with sqlite3.connect(self.path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO query_memories(question, sql, schema_elements_json, notes)
                VALUES (?, ?, ?, ?)
                """,
                (question, sql, json.dumps(schema_elements, sort_keys=True), notes),
            )
            return int(cursor.lastrowid)

    def add_correction(
        self,
        original_sql: str,
        fixed_sql: str,
        error: str,
        lesson: str,
        schema_elements: dict[str, list[str]],
    ) -> int:
        with sqlite3.connect(self.path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO corrections(
                    original_sql,
                    fixed_sql,
                    error,
                    lesson,
                    schema_elements_json
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    original_sql,
                    fixed_sql,
                    error,
                    lesson,
                    json.dumps(schema_elements, sort_keys=True),
                ),
            )
            return int(cursor.lastrowid)

    def add_tribal_knowledge(
        self,
        title: str,
        knowledge: str,
        tables: Iterable[str],
        columns: Iterable[str],
        operations: Iterable[str],
        skip_if_exists: bool = False,
    ) -> int:
        normalized_tables = sorted({_normalize(item) for item in tables if item})
        normalized_columns = sorted({_normalize(item) for item in columns if item})
        normalized_operations = sorted({item.upper() for item in operations if item})
        with sqlite3.connect(self.path) as conn:
            if skip_if_exists:
                existing = conn.execute(
                    "SELECT id FROM tribal_knowledge WHERE title = ?",
                    (title,),
                ).fetchone()
                if existing:
                    return int(existing[0])
            cursor = conn.execute(
                """
                INSERT INTO tribal_knowledge(
                    title,
                    knowledge,
                    tables_json,
                    columns_json,
                    operations_json
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    title,
                    knowledge,
                    json.dumps(normalized_tables),
                    json.dumps(normalized_columns),
                    json.dumps(normalized_operations),
                ),
            )
            return int(cursor.lastrowid)

    def retrieve_query_memories(
        self,
        question: str,
        limit: int = 3,
        min_score: float = 0.15,
    ) -> list[RetrievedMemory]:
        question_tokens = _tokens(question)
        if not question_tokens:
            return []
        with sqlite3.connect(self.path) as conn:
            rows = conn.execute(
                "SELECT id, question, sql, notes FROM query_memories ORDER BY id DESC"
            ).fetchall()
        matches: list[RetrievedMemory] = []
        for row in rows:
            candidate_tokens = _tokens(row[1])
            score = _jaccard(question_tokens, candidate_tokens)
            if score >= min_score:
                matches.append(
                    RetrievedMemory(
                        id=int(row[0]),
                        question=row[1],
                        sql=row[2],
                        notes=row[3],
                        score=score,
                    )
                )
        matches.sort(key=lambda item: item.score, reverse=True)
        return matches[:limit]

    def retrieve_tribal_knowledge(
        self,
        parsed_sql: ParsedSQL,
        limit: int = 5,
        min_score: float = 0.2,
    ) -> list[RetrievedKnowledge]:
        sql_tables = {_normalize(item) for item in parsed_sql.tables}
        sql_columns = {_normalize(item) for item in parsed_sql.columns}
        sql_operations = {item.upper() for item in parsed_sql.operations}

        with sqlite3.connect(self.path) as conn:
            rows = conn.execute(
                """
                SELECT id, title, knowledge, tables_json, columns_json, operations_json
                FROM tribal_knowledge
                ORDER BY id DESC
                """
            ).fetchall()

        matches: list[RetrievedKnowledge] = []
        for row in rows:
            tables = set(json.loads(row[3]))
            columns = set(json.loads(row[4]))
            operations = set(json.loads(row[5]))
            score = 0.0
            if tables and tables & sql_tables:
                score += 0.45
            if columns and columns & sql_columns:
                score += 0.25
            if operations and operations & sql_operations:
                score += 0.30
            if score >= min_score:
                matches.append(
                    RetrievedKnowledge(
                        id=int(row[0]),
                        title=row[1],
                        knowledge=row[2],
                        score=score,
                    )
                )
        matches.sort(key=lambda item: item.score, reverse=True)
        return matches[:limit]


def schema_elements_from_sql(parsed_sql: ParsedSQL) -> dict[str, list[str]]:
    return {
        "tables": sorted(parsed_sql.tables),
        "columns": sorted(parsed_sql.columns),
        "operations": sorted(parsed_sql.operations),
    }


def _tokens(value: str) -> set[str]:
    return {_normalize(token) for token in TOKEN_RE.findall(value)}


def _normalize(value: str) -> str:
    return value.strip().lower()


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)
