from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from querywise.models import ColumnInfo, ForeignKeyInfo, SchemaSummary, TableInfo


class SchemaExplorer:
    """Builds a compact schema summary from a SQLite database."""

    def __init__(self, database_path: str | Path, sample_size: int = 3):
        self.database_path = Path(database_path)
        self.sample_size = sample_size

    def explore(self) -> SchemaSummary:
        if not self.database_path.exists():
            raise FileNotFoundError(f"Database not found: {self.database_path}")

        with sqlite3.connect(self.database_path) as conn:
            conn.row_factory = sqlite3.Row
            table_names = self._table_names(conn)
            tables = [self._table_info(conn, name) for name in table_names]
        return SchemaSummary(tables=tables)

    def _table_names(self, conn: sqlite3.Connection) -> list[str]:
        rows = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()
        return [row["name"] for row in rows]

    def _table_info(self, conn: sqlite3.Connection, table_name: str) -> TableInfo:
        columns = [
            ColumnInfo(
                name=row["name"],
                data_type=row["type"],
                nullable=not bool(row["notnull"]),
                primary_key=bool(row["pk"]),
            )
            for row in conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        ]
        foreign_keys = [
            ForeignKeyInfo(
                column=row["from"],
                referenced_table=row["table"],
                referenced_column=row["to"],
            )
            for row in conn.execute(f'PRAGMA foreign_key_list("{table_name}")').fetchall()
        ]
        sample_rows = self._sample_rows(conn, table_name)
        return TableInfo(
            name=table_name,
            columns=columns,
            foreign_keys=foreign_keys,
            sample_rows=sample_rows,
        )

    def _sample_rows(self, conn: sqlite3.Connection, table_name: str) -> list[dict[str, Any]]:
        if self.sample_size <= 0:
            return []
        rows = conn.execute(
            f'SELECT * FROM "{table_name}" LIMIT ?',
            (self.sample_size,),
        ).fetchall()
        return [dict(row) for row in rows]
