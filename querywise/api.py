from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from shutil import copyfileobj
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile

from querywise.agent import QueryWiseAgent
from querywise.memory import MemoryStore
from querywise.models import KnowledgeCreateRequest, QueryRequest, QueryResponse
from querywise.sample_data import create_sample_finance_db
from querywise.schema import SchemaExplorer


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DB = DATA_DIR / "sample_finance.sqlite"
DEFAULT_MEMORY = DATA_DIR / "querywise_memory.sqlite"
UPLOAD_DIR = DATA_DIR / "uploads"


app = FastAPI(
    title="QueryWise",
    description="A self-improving Text-to-SQL agent for SQLite personal analytics.",
    version="0.1.0",
)


def get_agent() -> QueryWiseAgent:
    memory_store = MemoryStore(DEFAULT_MEMORY)
    return QueryWiseAgent(memory_store=memory_store)


@app.on_event("startup")
def startup() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if not DEFAULT_DB.exists():
        create_sample_finance_db(DEFAULT_DB)
    MemoryStore(DEFAULT_MEMORY).seed_default_knowledge()


@app.get("/")
def root() -> dict[str, str]:
    return {
        "name": "QueryWise",
        "message": "POST /query with a natural-language question to generate and run SQL.",
        "sample_database": str(DEFAULT_DB),
    }


@app.get("/schema")
def schema(database_path: str | None = None) -> dict[str, object]:
    db_path = Path(database_path) if database_path else DEFAULT_DB
    try:
        summary = SchemaExplorer(db_path).explore()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"database_path": str(db_path), "schema": summary.as_prompt_text()}


@app.post("/upload")
def upload_database(file: UploadFile = File(...)) -> dict[str, str]:
    if not file.filename or not file.filename.endswith((".db", ".sqlite", ".sqlite3")):
        raise HTTPException(
            status_code=400,
            detail="Upload a SQLite database with .db, .sqlite, or .sqlite3 extension.",
        )
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_DIR / f"{uuid4().hex}_{Path(file.filename).name}"
    with destination.open("wb") as output:
        copyfileobj(file.file, output)
    return {"database_path": str(destination)}


@app.post("/query", response_model=QueryResponse)
def query(request: QueryRequest) -> QueryResponse:
    db_path = Path(request.database_path) if request.database_path else DEFAULT_DB
    try:
        result = get_agent().answer(
            question=request.question,
            database_path=db_path,
            use_memory=request.use_memory,
            persist_memory=request.persist_memory,
            max_rows=request.max_rows,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return QueryResponse(
        question=result.question,
        sql=result.sql,
        rows=result.rows,
        columns=result.columns,
        explanation=result.explanation,
        used_memories=[asdict(item) for item in result.used_memories],
        used_knowledge=[asdict(item) for item in result.used_knowledge],
        warnings=result.warnings,
        chart=result.chart,
        agent_steps=result.agent_steps,
        repaired=result.repaired,
    )


@app.post("/memory/knowledge")
def add_knowledge(request: KnowledgeCreateRequest) -> dict[str, int]:
    memory = MemoryStore(DEFAULT_MEMORY)
    knowledge_id = memory.add_tribal_knowledge(
        title=request.title,
        knowledge=request.knowledge,
        tables=request.tables,
        columns=request.columns,
        operations=request.operations,
    )
    return {"id": knowledge_id}
