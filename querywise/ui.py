from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile

import streamlit as st

from querywise.agent import QueryWiseAgent
from querywise.memory import MemoryStore
from querywise.sample_data import create_sample_finance_db


DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_DB = DATA_DIR / "sample_finance.sqlite"
DEFAULT_MEMORY = DATA_DIR / "querywise_memory.sqlite"


def main() -> None:
    st.set_page_config(page_title="QueryWise", layout="wide")
    st.title("QueryWise: Memory-Augmented Text-to-SQL")
    st.write(
        "Ask natural-language analytics questions over SQLite. QueryWise shows "
        "the SQL, results, interpretation, chart suggestion, and memory used."
    )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DEFAULT_DB.exists():
        create_sample_finance_db(DEFAULT_DB)

    uploaded = st.file_uploader("Upload a SQLite database", type=["db", "sqlite", "sqlite3"])
    if uploaded:
        with NamedTemporaryFile(delete=False, suffix=".sqlite") as tmp:
            tmp.write(uploaded.getbuffer())
            db_path = Path(tmp.name)
    else:
        db_path = DEFAULT_DB
        st.caption(f"Using bundled sample finance database: {DEFAULT_DB}")

    question = st.text_input(
        "Ask a question",
        value="Show my top 10 merchants by total spend.",
    )
    col_a, col_b = st.columns(2)
    use_memory = col_a.checkbox("Use memory", value=True)
    persist_memory = col_b.checkbox("Save successful query memory", value=True)

    if st.button("Run Query", type="primary") and question.strip():
        agent = QueryWiseAgent(memory_store=MemoryStore(DEFAULT_MEMORY))
        with st.spinner("Generating, validating, and executing SQL..."):
            result = agent.answer(
                question=question,
                database_path=db_path,
                use_memory=use_memory,
                persist_memory=persist_memory,
            )

        st.subheader("Generated SQL")
        st.code(result.sql, language="sql")
        st.subheader("Result")
        st.dataframe(result.rows, use_container_width=True)
        st.subheader("Interpretation")
        st.write(result.explanation)

        if result.chart:
            st.subheader("Chart")
            chart_type = result.chart["type"]
            x_axis = result.chart["x"]
            y_axis = result.chart["y"]
            chart_data = {row[x_axis]: row[y_axis] for row in result.rows}
            if chart_type == "line":
                st.line_chart(chart_data)
            else:
                st.bar_chart(chart_data)

        with st.expander("Agent steps"):
            for step in result.agent_steps:
                st.write(f"- {step}")
        with st.expander("Memory used"):
            st.write("Query memories", result.used_memories)
            st.write("Tribal knowledge", result.used_knowledge)
        if result.warnings:
            st.warning("\n".join(result.warnings))


if __name__ == "__main__":
    main()
