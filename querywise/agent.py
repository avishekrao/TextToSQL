from __future__ import annotations

import sqlite3
from dataclasses import asdict
from pathlib import Path

from sqlglot.errors import ParseError

from querywise.generator import HeuristicSQLGenerator, SQLDraft
from querywise.memory import MemoryStore, schema_elements_from_sql
from querywise.models import QueryResult
from querywise.schema import SchemaExplorer
from querywise.sql_parser import parse_sql_features
from querywise.validator import SQLValidator, execute_readonly


class QueryWiseAgent:
    """Coordinates schema exploration, generation, memory, validation, and repair."""

    def __init__(
        self,
        memory_store: MemoryStore | None = None,
        generator: HeuristicSQLGenerator | None = None,
        validator: SQLValidator | None = None,
    ):
        self.memory_store = memory_store or MemoryStore()
        self.memory_store.seed_default_knowledge()
        self.generator = generator or HeuristicSQLGenerator()
        self.validator = validator or SQLValidator()

    def answer(
        self,
        question: str,
        database_path: str | Path,
        use_memory: bool = True,
        persist_memory: bool = True,
        max_rows: int = 100,
    ) -> QueryResult:
        db_path = str(database_path)
        schema = SchemaExplorer(db_path).explore()
        steps: list[str] = ["Explored SQLite schema and row samples."]
        warnings: list[str] = []

        memories = (
            self.memory_store.retrieve_query_memories(question)
            if use_memory
            else []
        )
        if memories:
            steps.append(f"Retrieved {len(memories)} similar successful query memories.")

        draft = self.generator.generate(question, schema, memories)
        steps.append("Generated first SQL draft.")
        current_sql = draft.sql
        explanations = [draft.explanation]

        used_knowledge = []
        try:
            parsed_draft = parse_sql_features(current_sql)
            if use_memory:
                used_knowledge = self.memory_store.retrieve_tribal_knowledge(parsed_draft)
            if used_knowledge:
                knowledge_draft = self.generator.revise_with_knowledge(
                    question,
                    current_sql,
                    used_knowledge,
                )
                explanations.append(knowledge_draft.explanation)
                if knowledge_draft.sql != current_sql:
                    current_sql = knowledge_draft.sql
                    steps.append(
                        "Revised SQL using generated-SQL-derived tribal knowledge."
                    )
        except ParseError as exc:
            warnings.append(f"Could not parse first draft for knowledge retrieval: {exc}")

        repaired = False
        first_failed_sql: str | None = None
        first_failure: str | None = None
        for attempt in range(3):
            validation = self.validator.validate(current_sql, schema)
            warnings.extend(validation.warnings)
            if not validation.ok:
                failure = "; ".join(validation.errors)
                if first_failed_sql is None:
                    first_failed_sql = current_sql
                    first_failure = failure
                repair = self.generator.repair(question, current_sql, failure, schema)
                if repair is None:
                    raise ValueError(f"Generated SQL failed validation: {failure}")
                current_sql = repair.sql
                repaired = True
                explanations.append(repair.explanation)
                steps.append(f"Repaired validation failure on attempt {attempt + 1}.")
                continue

            try:
                columns, rows, execution_warnings = execute_readonly(
                    db_path,
                    current_sql,
                    max_rows=max_rows,
                )
                warnings.extend(execution_warnings)
                steps.append("Executed validated SQL.")
                break
            except sqlite3.Error as exc:
                failure = str(exc)
                if first_failed_sql is None:
                    first_failed_sql = current_sql
                    first_failure = failure
                repair = self.generator.repair(question, current_sql, failure, schema)
                if repair is None:
                    raise RuntimeError(f"SQL execution failed: {failure}") from exc
                current_sql = repair.sql
                repaired = True
                explanations.append(repair.explanation)
                steps.append(f"Repaired runtime failure on attempt {attempt + 1}.")
        else:
            raise RuntimeError("SQL repair loop exhausted without a valid result.")

        final_features = parse_sql_features(current_sql)
        schema_elements = schema_elements_from_sql(final_features)
        if repaired and first_failed_sql and first_failure and persist_memory:
            self.memory_store.add_correction(
                original_sql=first_failed_sql,
                fixed_sql=current_sql,
                error=first_failure,
                lesson="Repair produced a validated executable SQL query.",
                schema_elements=schema_elements,
            )
            steps.append("Stored a correction lesson.")

        if persist_memory:
            self.memory_store.add_query_memory(
                question=question,
                sql=current_sql,
                schema_elements=schema_elements,
                notes="Successful validated query.",
            )
            steps.append("Stored successful query memory.")

        return QueryResult(
            question=question,
            sql=current_sql,
            rows=rows,
            columns=columns,
            explanation=" ".join(explanations),
            schema_summary=schema.as_prompt_text(),
            used_memories=memories,
            used_knowledge=used_knowledge,
            warnings=warnings,
            chart=_chart_suggestion(rows),
            agent_steps=steps,
            repaired=repaired,
        )


def result_to_dict(result: QueryResult) -> dict[str, object]:
    payload = asdict(result)
    payload.pop("schema_summary", None)
    return payload


def _chart_suggestion(rows: list[dict[str, object]]) -> dict[str, object] | None:
    if not rows:
        return None
    columns = list(rows[0].keys())
    numeric_columns = [
        column for column in columns if isinstance(rows[0].get(column), (int, float))
    ]
    text_columns = [
        column for column in columns if isinstance(rows[0].get(column), str)
    ]
    if not numeric_columns or not text_columns:
        return None
    x_column = text_columns[0]
    y_column = numeric_columns[0]
    if "month" in x_column.lower() or "date" in x_column.lower():
        chart_type = "line"
    else:
        chart_type = "bar"
    return {"type": chart_type, "x": x_column, "y": y_column}
