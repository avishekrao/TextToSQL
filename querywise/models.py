from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    data_type: str
    nullable: bool
    primary_key: bool = False


@dataclass(frozen=True)
class ForeignKeyInfo:
    column: str
    referenced_table: str
    referenced_column: str


@dataclass(frozen=True)
class TableInfo:
    name: str
    columns: list[ColumnInfo]
    foreign_keys: list[ForeignKeyInfo] = field(default_factory=list)
    sample_rows: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class SchemaSummary:
    tables: list[TableInfo]

    def table_names(self) -> set[str]:
        return {table.name for table in self.tables}

    def columns_by_table(self) -> dict[str, set[str]]:
        return {
            table.name: {column.name for column in table.columns}
            for table in self.tables
        }

    def as_prompt_text(self) -> str:
        chunks: list[str] = []
        for table in self.tables:
            columns = ", ".join(
                f"{column.name} {column.data_type}".strip()
                for column in table.columns
            )
            chunks.append(f"Table {table.name}: {columns}")
            if table.foreign_keys:
                fks = ", ".join(
                    f"{fk.column} -> {fk.referenced_table}.{fk.referenced_column}"
                    for fk in table.foreign_keys
                )
                chunks.append(f"  Foreign keys: {fks}")
            if table.sample_rows:
                chunks.append(f"  Sample rows: {table.sample_rows[:3]}")
        return "\n".join(chunks)


@dataclass(frozen=True)
class ParsedSQL:
    tables: set[str]
    columns: set[str]
    qualified_columns: set[tuple[str, str]]
    operations: set[str]


@dataclass(frozen=True)
class RetrievedKnowledge:
    id: int
    title: str
    knowledge: str
    score: float


@dataclass(frozen=True)
class RetrievedMemory:
    id: int
    question: str
    sql: str
    notes: str
    score: float


@dataclass(frozen=True)
class QueryResult:
    question: str
    sql: str
    rows: list[dict[str, Any]]
    columns: list[str]
    explanation: str
    schema_summary: str
    used_memories: list[RetrievedMemory]
    used_knowledge: list[RetrievedKnowledge]
    warnings: list[str]
    chart: dict[str, Any] | None
    agent_steps: list[str]
    repaired: bool = False


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1)
    database_path: str | None = None
    use_memory: bool = True
    persist_memory: bool = True
    max_rows: int = Field(100, ge=1, le=1000)


class QueryResponse(BaseModel):
    question: str
    sql: str
    rows: list[dict[str, Any]]
    columns: list[str]
    explanation: str
    used_memories: list[dict[str, Any]]
    used_knowledge: list[dict[str, Any]]
    warnings: list[str]
    chart: dict[str, Any] | None
    agent_steps: list[str]
    repaired: bool


class KnowledgeCreateRequest(BaseModel):
    title: str = Field(..., min_length=1)
    knowledge: str = Field(..., min_length=1)
    tables: list[str] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)
    operations: list[str] = Field(default_factory=list)
