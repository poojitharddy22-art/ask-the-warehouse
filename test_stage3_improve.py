"""Checks the V6 and V7 fixes. No Ollama needed.  Run: python -m pytest -q"""
import pytest

import stage1_ask as stage1
import stage2_ask as stage2
import stage3_improve as improve
from build_warehouse import build
from eval_questions import FINAL, PRACTICE
from guardrails import check_dates, check_shape, read_facts

# Real queries llama3.1:8b wrote for the practice questions.
NO_END = ("SELECT SUM(quantity * unit_price * (1 - discount)) AS revenue FROM fact_sales AS T1 "
          "INNER JOIN dim_product AS T2 ON T1.product_id = T2.product_id WHERE T2.category = 'Lighting' "
          "AND T1.order_date >= '2024-01-01' AND T1.status = 'Completed'")
NO_START = ("SELECT COUNT(DISTINCT order_id) FROM fact_sales "
            "WHERE order_date < '2025-01-01' AND status = 'Completed'")
START = "SELECT COUNT(*) FROM fact_sales WHERE order_date >= '2025-01-01'"


def test_open_ended_dates_are_rejected():
    assert "no end" in check_dates(NO_END, PRACTICE[0][1])[0]
    assert "no start" in check_dates(NO_START, PRACTICE[-1][1])[0]
    assert "no end" in check_dates("SELECT 1 FROM fact_sales WHERE '2025-01-01' <= order_date", "In 2025?")[0]


@pytest.mark.parametrize("sql, question", [
    (START, "How many orders since the start of 2025?"),
    (NO_START, "How many completed orders before 2025?"),
    (START + " AND order_date < '2026-01-01'", "How many orders in 2025?"),
    ("SELECT COUNT(*) FROM fact_sales WHERE order_date BETWEEN '2025-01-01' AND '2025-12-31'", "In 2025?"),
    ("SELECT COUNT(*) FROM fact_sales", "How many rows?"),
])
def test_good_date_filters_pass(sql, question):
    assert check_dates(sql, question) == []


def test_every_answer_key_passes_the_date_check():
    for question, sql in stage1.ANSWER_KEY + [(q, s) for _, q, s in PRACTICE + FINAL if s]:
        assert check_dates(sql, question) == [], question


def test_v6_sends_the_date_hint_back_and_accepts_the_fix(tmp_path, monkeypatch):
    build(tmp_path / "t.duckdb")
    fixed = NO_END.replace("AND T1.status", "AND T1.order_date < '2025-01-01' AND T1.status")
    replies = [stage1.SqlAnswer(plan="", sql=sql).model_dump_json() for sql in (NO_END, fixed)]
    monkeypatch.setattr(stage2, "ask_model", lambda messages: replies.pop(0))
    monkeypatch.setattr(improve.stage3, "data_check", lambda *a: improve.stage3.DataCheck(
        needed="", reason="", can_answer=True))
    with stage1.connect(tmp_path / "t.duckdb") as con:
        outcome = improve.answer_v6(con, read_facts(con), PRACTICE[0][1])
    assert f"{outcome.rows[0][0]:.2f}" == "71939.75" and len(outcome.problems) == 1


# Real queries llama3.1:8b wrote for "How many different customers had at least one completed order in 2025?"
PLACEHOLDER = ("SELECT COUNT(DISTINCT customer_id) FROM fact_sales WHERE status = 'Completed' "
               "AND EXTRACT(YEAR FROM order_date) = ? GROUP BY customer_id HAVING COUNT(DISTINCT order_id) > 0")
ALL_ONES = PLACEHOLDER.replace("?", "2025")


def test_placeholders_and_pointless_counts_are_rejected():
    assert "real value" in check_shape(PLACEHOLDER)[0]
    assert "Remove the GROUP BY" in check_shape(ALL_ONES)[0]


def test_good_queries_pass_the_shape_check():
    good = ["SELECT region, COUNT(DISTINCT T1.customer_id) FROM fact_sales T1 JOIN dim_customer T2 "
            "ON T1.customer_id = T2.customer_id GROUP BY region"]
    for sql in good + [s for _, s in stage1.ANSWER_KEY] + [s for _, _, s in PRACTICE + FINAL if s]:
        assert check_shape(sql) == [], sql


def test_known_gaps_are_refused_without_a_model():
    for _, question, sql in PRACTICE:
        assert (improve.known_gap(question) is None) == (sql is not None), question


def test_known_gaps_never_block_a_question_we_can_answer():
    for question in [q for q, _ in stage1.ANSWER_KEY] + [q for _, q, s in PRACTICE + FINAL if s]:
        assert improve.known_gap(question) is None, question


def test_ready_rule():
    right, bad, refused = ["right"] * 3, ["right", "wrong but looks fine", "right"], ["refused by mistake"] * 3
    six = [["right"]] * 6
    assert improve.ready_for_final([right] * 10 + [bad] * 2, six)
    assert not improve.ready_for_final([right] * 9 + [bad] * 3, six)
    assert not improve.ready_for_final([right] * 11 + [refused], six)
    assert not improve.ready_for_final([right] * 12, [["wrong but looks fine"]] + six[1:])
