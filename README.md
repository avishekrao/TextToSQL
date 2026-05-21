# QueryWise: A Self-Improving Text-to-SQL Agent

QueryWise is a memory-augmented Text-to-SQL agent for personal analytics over
SQLite databases. A user can ask natural-language questions, inspect the
generated SQL, run it safely, see an explanation and chart suggestion, and let
the agent save reusable lessons for future questions.

The implementation focuses on the agent architecture rather than simply wrapping
a model around SQL:

- **Schema explorer**: reads tables, columns, types, foreign keys, and sample rows.
- **SQL generation loop**: drafts SQL from the question and schema summary.
- **Validation layer**: blocks destructive statements, checks table/column
  references, and keeps execution read-only.
- **Repair loop**: catches validation/runtime failures and asks the generator to
  produce a fixed SQL query.
- **Memory layer**: stores successful question/SQL pairs, correction lessons,
  and structured "tribal knowledge".
- **Generated-SQL-based knowledge retrieval**: parses the first SQL draft,
  extracts tables/columns/operators, retrieves applicable knowledge, and revises
  the SQL before execution.
- **Evaluation harness**: compares baseline and memory-augmented agents on
  execution accuracy, SQL validity, repair success rate, average steps, and
  memory hit rate.

The bundled sample database uses the personal finance version:

- `transactions`
- `merchants`
- `categories`
- `accounts`
- `budgets`

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create or refresh the bundled finance database:

```bash
python - <<'PY'
from querywise.sample_data import create_sample_finance_db
create_sample_finance_db("data/sample_finance.sqlite")
PY
```

Run the API:

```bash
uvicorn querywise.api:app --reload
```

Then send a query:

```bash
curl -X POST http://127.0.0.1:8000/query \
  -H 'Content-Type: application/json' \
  -d '{"question":"Show my top 10 merchants by total spend."}'
```

Run the Streamlit UI:

```bash
streamlit run querywise/ui.py
```

Run tests and the evaluation harness:

```bash
pytest
python -m querywise.evaluation
```

## Example questions

- "Which categories had the highest spending growth month over month?"
- "Show my top 10 merchants by total spend."
- "Show spending by merchant category."
- "Compare actual spend to budget."

## Tribal knowledge example

QueryWise seeds this structured lesson:

> For merchant category analysis, use `transactions.category`, not
> `merchants.type`.

It applies when generated SQL references the `transactions` table and uses
category-analysis operations such as `GROUP BY`, `WHERE`, or aggregation. The
agent retrieves this lesson from parsed SQL features, not only from the natural
language question, mirroring the Tk-Boost idea of storing corrective tribal
knowledge instead of raw conversation logs.

## API endpoints

- `GET /schema`: show a compact schema summary for a database.
- `POST /upload`: upload a `.db`, `.sqlite`, or `.sqlite3` file.
- `POST /query`: generate, validate, execute, explain, and optionally memorize a query.
- `POST /memory/knowledge`: add a structured tribal knowledge entry.

`POST /query` body:

```json
{
  "question": "Show spending by merchant category.",
  "database_path": "data/sample_finance.sqlite",
  "use_memory": true,
  "persist_memory": true,
  "max_rows": 100
}
```

## Evaluation metrics

`python -m querywise.evaluation` reports:

| Metric | Meaning |
| --- | --- |
| execution accuracy | Percent of benchmark questions whose executed result matches the expected result |
| SQL validity | Percent of generated SQL queries that validate and execute |
| repair success rate | Percent of cases that required a repair and finished successfully |
| average agent steps | Mean number of schema/generation/memory/validation/execution steps |
| memory hit rate | Percent of questions that used retrieved query memory or tribal knowledge |

The default benchmark contains 50 finance-analysis paraphrases spanning top
merchant spend, merchant category analysis, month-over-month category growth,
and budget-vs-actual questions.
