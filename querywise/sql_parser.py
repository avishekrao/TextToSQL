from __future__ import annotations

from sqlglot import exp, parse_one

from querywise.models import ParsedSQL


def parse_sql_features(sql: str) -> ParsedSQL:
    """Extract coarse SQL features used for validation and memory retrieval."""

    expression = parse_one(sql, read="sqlite")
    tables: set[str] = set()
    columns: set[str] = set()
    qualified_columns: set[tuple[str, str]] = set()
    alias_to_table: dict[str, str] = {}
    cte_names = {
        cte.alias_or_name
        for cte in expression.find_all(exp.CTE)
        if cte.alias_or_name
    }

    for table in expression.find_all(exp.Table):
        table_name = table.name
        if table_name and table_name not in cte_names:
            tables.add(table_name)
            alias = table.alias
            if alias:
                alias_to_table[alias] = table_name
            alias_to_table[table_name] = table_name

    for column in expression.find_all(exp.Column):
        column_name = column.name
        if not column_name or column_name == "*":
            continue
        columns.add(column_name)
        qualifier = column.table
        if qualifier:
            qualified_columns.add((alias_to_table.get(qualifier, qualifier), column_name))

    operations = _operations(expression)
    return ParsedSQL(
        tables=tables,
        columns=columns,
        qualified_columns=qualified_columns,
        operations=operations,
    )


def _operations(expression: exp.Expression) -> set[str]:
    operations: set[str] = set()
    if list(expression.find_all(exp.Join)):
        operations.add("JOIN")
    if list(expression.find_all(exp.Group)):
        operations.add("GROUP BY")
    if list(expression.find_all(exp.Where)):
        operations.add("WHERE")
    if list(expression.find_all(exp.Order)):
        operations.add("ORDER BY")
    if list(expression.find_all(exp.Having)):
        operations.add("HAVING")
    if list(expression.find_all(exp.Limit)):
        operations.add("LIMIT")
    if list(expression.find_all(exp.Window)):
        operations.add("WINDOW")
    for aggregate in (exp.Sum, exp.Avg, exp.Count, exp.Min, exp.Max):
        if list(expression.find_all(aggregate)):
            operations.add("AGGREGATE")
            break
    return operations
