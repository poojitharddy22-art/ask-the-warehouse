"""Checks the log and the screen. No Ollama needed.  Run: python -m pytest -q"""
import pytest
from streamlit.testing.v1 import AppTest

import stage1_ask as stage1
import stage2_ask as stage2
import stage3_evaluate as stage3
import stage4_server as server
import tracing
from build_warehouse import DB_PATH, build

GOOD = stage1.ANSWER_KEY[2][1]
BAD = GOOD.replace(" JOIN dim_product USING (product_id)", "")


@pytest.fixture(autouse=True)
def private_log(tmp_path, monkeypatch):
    monkeypatch.setattr(tracing, "TRACE_PATH", tmp_path / "traces.jsonl")
    if not DB_PATH.exists():
        build()


def fake_model(monkeypatch, *queries):
    replies = [stage1.SqlAnswer(plan="", sql=sql).model_dump_json() for sql in queries]
    monkeypatch.setattr(stage2, "ask_model", lambda messages: replies.pop(0))
    monkeypatch.setattr(stage3, "data_check", lambda *a: stage3.DataCheck(
        needed="", reason="category and order columns", can_answer=True))


def test_log_survives_a_damaged_line():
    tracing.save_trace("app", "First?", "answered", [])
    with open(tracing.TRACE_PATH, "a") as file:
        file.write("{broken\n")
    tracing.save_trace("app", "Second?", "refused", [])
    assert [trace["question"] for trace in tracing.read_traces()] == ["Second?", "First?"]


def test_screen_answers_and_logs_every_try(monkeypatch):
    fake_model(monkeypatch, BAD, GOOD)
    app = AppTest.from_file("app.py", default_timeout=60).run()
    app.text_input[0].set_value("Show each category and its revenue in 2025.")
    app.button[0].click().run()
    assert not app.exception and len(app.dataframe[0].value) == 4
    steps = tracing.read_traces()[0]["steps"]
    assert [step["ok"] for step in steps] == [True, False, True]
    assert steps[1]["sql"] == BAD and "JOIN dim_product" in steps[1]["detail"]


def test_screen_refuses_profit_without_a_model():
    app = AppTest.from_file("app.py", default_timeout=60).run()
    next(b for b in app.button if b.label == "What was our profit in 2025?").click().run()
    assert not app.exception and "does not hold costs" in " ".join(m.value for m in app.markdown)
    assert tracing.read_traces()[0]["result"] == "refused"


def test_reporting_a_wrong_answer_is_logged(monkeypatch):
    fake_model(monkeypatch, stage1.ANSWER_KEY[1][1])
    app = AppTest.from_file("app.py", default_timeout=60).run()
    next(b for b in app.button if b.label.startswith("How many completed")).click().run()
    assert app.metric[0].value == "604"
    next(b for b in app.button if b.label == "This answer is wrong").click().run()
    assert not app.exception and tracing.read_traces()[0]["result"] == "reported wrong"


def test_mcp_calls_are_logged_too():
    server.run_query("Tidy up", "DROP TABLE fact_sales")
    trace = tracing.read_traces()[0]
    assert (trace["source"], trace["result"]) == ("mcp", "refused")
