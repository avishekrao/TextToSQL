from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from sqlglot import exp, parse_one
from sqlglot.errors import ParseError

from querywise.models import SchemaSummary
from querywise.sql_parser import parse_sql_features


DESTRUCTIVE_EXPRESSIONS = tuple(
    item
    for item in (
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Insert", None),
        getattr(exp, "Merge", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Update", None),
    )
    if item is not None
)

DESTRUCTIVE_WORDS = re.compile(
    r"\b(ALTER|CREATE|DELETE|DROP|INSERT|MERGE|REPLACE|TRUNCATE|UPDATE|VACUUM)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]


class SQLValidator:
    """Validates generated SQL before execution."""

    def validate(self, sql: str, schema: SchemaSummary) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []
        stripped = sql.strip().rstrip(";")

        if not stripped:
            return ValidationResult(False, ["SQL is empty."], warnings)
        if ";" in stripped:
            errors.append("Only one SQL statement is allowed.")
        if DESTRUCTIVE_WORDS.search(stripped):
            errors.append("Destructive or mutating SQL statements are blocked.")

        try:
            expression = parse_one(stripped, read="sqlite")
        except ParseError as exc:
            return ValidationResult(False, [f"SQL parse error: {exc}"], warnings)

        if not isinstance(expression, (exp.Select, exp.Union)):
            errors.append("Only read-only SELECT queries are allowed.")
        if list(expression.find_all(*DESTRUCTIVE_EXPRESSIONS)):
            errors.append("Destructive or mutating SQL expressions are blocked.")

        feature_errors = self._validate_references(stripped, schema)
        errors.extend(feature_errors)
        return ValidationResult(ok=not errors, errors=errors, warnings=warnings)

    def _validate_references(self, sql: str, schema: SchemaSummary) -> list[str]:
        errors: list[str] = []
        table_names = schema.table_names()
        columns_by_table = schema.columns_by_table()
        parsed = parse_sql_features(sql)

        for table in sorted(parsed.tables):
            if table not in table_names:
                errors.append(f"Unknown table referenced: {table}")

        referenced_tables = parsed.tables & table_names
        for table, column in sorted(parsed.qualified_columns):
            if table in columns_by_table and column not in columns_by_table[table]:
                errors.append(f"Unknown column referenced: {table}.{column}")

        has_cte = sql.lstrip().upper().startswith("WITH")
        if has_cte:
            return errors

        expression = parse_one(sql, read="sqlite")
        output_aliases = {
            item.alias
            for item in expression.expressions
            if getattr(item, "alias", None)
        }

        for column in sorted(parsed.columns):
            if column == "*" or column in output_aliases:
                continue
            matching_tables = [
                table
                for table in referenced_tables
                if column in columns_by_table.get(table, set())
            ]
            if not matching_tables and referenced_tables:
                errors.append(f"Unknown column referenced: {column}")
        return errors


def execute_readonly(
    database_path: str,
    sql: str,
    max_rows: int = 100,
) -> tuple[list[str], list[dict[str, object]], list[str]]:
    """Execute a validated SELECT statement and return columns, rows, warnings."""

    warnings: list[str] = []
    limited_sql = _with_limit(sql, max_rows)
    with sqlite3.connect(database_path) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(limited_sql)
        rows = cursor.fetchall()
        columns = [description[0] for description in cursor.description]

    materialized = [dict(row) for row in rows]
    if not materialized:
        warnings.append("Query returned no rows. Check filters or join assumptions.")
    return columns, materialized, warnings


def _with_limit(sql: str, max_rows: int) -> str:
    parsed = parse_one(sql.strip().rstrip(";"), read="sqlite")
    if list(parsed.find_all(exp.Limit)):
        return parsed.sql(dialect="sqlite")
    return parsed.limit(max_rows).sql(dialect="sqlite")
