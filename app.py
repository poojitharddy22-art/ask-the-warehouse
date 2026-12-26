"""Ask the Warehouse, Stage 5: a simple screen.

Run:  python -m streamlit run app.py
Needs: Ollama running.
"""
import pandas as pd
import streamlit as st

import stage1_ask as stage1
from build_warehouse import DB_PATH
from guardrails import read_facts
from stage3_improve import answer_v7
from tracing import read_traces, save_trace

EXAMPLES = [
    "Show each region and its revenue in 2025.",
    "How many completed orders were there in 2025?",
    "What was our profit in 2025?",
]

st.set_page_config(page_title="Ask the Warehouse", page_icon=":material/database:")


def tidy_names(columns: list[str]) -> list[str]:
    """total_revenue becomes "Total revenue". An unnamed SUM(...) becomes "Value"."""
    names = []
    for column in columns:
        name = "Value" if "(" in column else column.replace("_", " ").capitalize()
        names.append(f"{name} {len(names) + 1}" if name in names else name)
    return names


def ask(question: str) -> dict:
    with stage1.connect() as con:
        outcome = answer_v7(con, read_facts(con), question)
        columns = tidy_names([column[0] for column in con.description]) if outcome.rows is not None else []
    answered = outcome.rows is not None
    save_trace("app", question, "answered" if answered else "refused", outcome.steps)
    table = None
    if answered:
        table = pd.DataFrame(outcome.rows, columns=columns)
        for column in table:  # exact decimals become plain numbers, so they sort and chart
            if any(hasattr(value, "quantize") for value in table[column]):
                table[column] = table[column].astype(float)
    return {"question": question, "table": table, "sql": outcome.sql,
            "problems": outcome.problems, "steps": outcome.steps}


def show_answer(result: dict) -> None:
    st.subheader(result["question"])
    table = result["table"]
    if table is None:
        st.warning("I can't give you an answer I trust.", icon=":material/block:")
        st.write(result["problems"][-1])
    elif table.shape == (1, 1) and pd.api.types.is_number(table.iat[0, 0]):
        value = table.iat[0, 0]
        st.metric("Answer", f"{value:,.2f}" if isinstance(value, float) else f"{value:,}")
    else:
        st.dataframe(table, hide_index=True, column_config={
            column: st.column_config.NumberColumn(format="%,.2f") for column in table.select_dtypes("float")})
        names, numbers = table.columns[0], table.columns[-1]
        if (table.shape[1] == 2 and 1 < len(table) <= 20 and names != numbers
                and pd.api.types.is_numeric_dtype(table[numbers])):
            st.bar_chart(table, x=names, y=numbers)

    if table is not None:
        st.caption("Money is in US dollars. AI wrote this SQL, so check it before you rely on the number.")
        st.code(result["sql"], language="sql", wrap_lines=True)
    with st.expander("What happened, step by step"):
        for step in result["steps"]:
            st.markdown(f"{'✅' if step['ok'] else '⛔'} **{step['step']}** ({step['seconds']}s)")
            st.text(step["detail"])
            if step["sql"] and not step["ok"]:
                st.code(step["sql"], language="sql", wrap_lines=True)

    if table is not None:
        if result.get("reported"):
            st.success("Saved. Turn it into a new test question.")
        elif st.button("This answer is wrong", icon=":material/flag:"):
            save_trace("app", result["question"], "reported wrong", result["steps"])
            result["reported"] = True
            st.rerun()


def ask_page() -> None:
    question = None
    with st.form("ask", border=False):
        typed = st.text_input("Your question", placeholder="What was the revenue in March 2024?", max_chars=300)
        if st.form_submit_button("Ask", type="primary") and typed.strip():
            question = typed.strip()
    st.caption("Or try one of these:")
    for example in EXAMPLES:
        if st.button(example):
            question = example

    if question:
        st.session_state.pop("result", None)
        try:
            with st.spinner("Writing SQL and checking it. A local model can take a minute."):
                st.session_state.result = ask(question)
        except ConnectionError:
            st.error("Could not reach Ollama. Open the Ollama app, then ask again.")
        except Exception as error:  # for example, the model is not downloaded
            st.error(f"Something went wrong: {error}")
    if "result" in st.session_state:
        show_answer(st.session_state.result)


def log_page() -> None:
    traces = read_traces()
    if not traces:
        st.info("No questions yet. Ask one first.")
        return
    results = [trace["result"] for trace in traces]
    asked = [trace for trace in traces if trace["result"] != "reported wrong"]
    left, middle, right = st.columns(3)
    left.metric("Questions", len(asked))
    middle.metric("Refused", results.count("refused"))
    right.metric("Reported wrong", results.count("reported wrong"))
    st.dataframe(pd.DataFrame([{
        "Time": trace["time"].replace("T", " "), "From": trace["source"], "Question": trace["question"],
        "Result": trace["result"], "Failed checks": sum(not step["ok"] for step in trace["steps"]),
        "Seconds": trace["seconds"]} for trace in traces]), hide_index=True)
    st.caption("The full detail, including every rejected query, is in traces.jsonl on this computer.")


st.title("Ask the Warehouse")
st.write("Ask a sales question in plain English. Python checks every query before you see a number.")
if not DB_PATH.exists():
    st.error("No warehouse yet. Run this first: python build_warehouse.py")
    st.stop()
ask_tab, log_tab = st.tabs(["Ask", "Log"])
with ask_tab:
    ask_page()
with log_tab:
    log_page()
