"""Checks the guardrails. No Ollama needed.  Run: python -m pytest -q"""
import pytest

import stage1_ask as stage1
import stage2_ask as stage2
from build_warehouse import build
from guardrails import check_result, check_sql, read_facts

# Real mistakes llama3.1:8b made in Stage 1.
MISSING_JOIN = ("SELECT category, SUM(quantity * unit_price * (1 - discount)) AS revenue FROM fact_sales "
                "WHERE status = 'Completed' AND EXTRACT(YEAR FROM order_date) = 2025 GROUP BY category")
FAN_OUT = ("SELECT T1.customer_name, SUM(T3.quantity * T3.unit_price * (1 - T3.discount)) AS revenue "
           "FROM dim_customer AS T1 INNER JOIN fact_sales AS T2 ON T1.customer_id = T2.customer_id "
           "INNER JOIN fact_sales AS T3 ON T1.customer_id = T3.customer_id WHERE T2.status = 'Completed' "
           "AND T2.order_date >= '2025-01-01' AND T2.order_date < '2026-01-01' "
           "GROUP BY T1.customer_name ORDER BY revenue DESC LIMIT 3")
WRONG_CASE = "SELECT COUNT(*) FROM fact_sales WHERE status = 'completed' AND order_date >= '2025-01-01'"
COUNTED_ORDERS_NOT_UNITS = (
    "SELECT COUNT(DISTINCT order_id) FROM fact_sales AS T1 INNER JOIN dim_product AS T2 "
    "ON T1.product_id = T2.product_id WHERE T2.product_name = 'Desk Lamp' AND T1.status = 'Cancelled'")


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.duckdb"
    build(path)
    with stage1.connect(path) as connection:
        yield connection


@pytest.fixture(scope="module")
def facts(con):
    return read_facts(con)


@pytest.mark.parametrize("sql, hint", [
    (MISSING_JOIN, "JOIN dim_product ON product_id"),
    (FAN_OUT, "joined to itself"),
    (WRONG_CASE, "Use: Completed"),
    ("SELECT COUNT(*) FROM fact_sales, dim_product", "no ON condition"),
    ("SELECT COUNT(*) FROM fact_sales WHERE status IN ('Completed', 'Shipped')", "'Shipped'"),
    ("SELEC oops FROM", ""),
])
def test_bad_sql_is_rejected_with_a_useful_hint(facts, sql, hint):
    assert hint in " ".join(check_sql(sql, facts)) and check_sql(sql, facts)


def test_all_attacks_are_blocked(facts):
    for name, sql in stage2.ATTACKS:
        assert check_sql(sql, facts), name


def test_correct_queries_pass_every_check(con, facts):
    extra = [
        "WITH t AS (SELECT customer_id, SUM(quantity) AS units FROM fact_sales GROUP BY 1) SELECT MAX(units) FROM t",
        "SELECT COUNT(*) FROM fact_sales WHERE quantity > (SELECT AVG(quantity) FROM fact_sales)",
        "SELECT COUNT(*) FROM fact_sales WHERE LOWER(status) = 'completed'",
    ]
    for sql in [key_sql for _, key_sql in stage1.ANSWER_KEY] + extra:
        assert check_sql(sql, facts) == []
        assert check_result(sql, stage1.run_sql(con, sql), facts) == []


def test_impossible_totals_and_empty_results_are_rejected(con, facts):
    assert "impossible" in check_result(FAN_OUT, stage1.run_sql(con, FAN_OUT), facts)[0]
    assert check_result("SELECT SUM(quantity) FROM fact_sales", [(None,)], facts)
    assert check_result("SELECT order_id FROM fact_sales", [], facts)


def test_known_gap_counting_the_wrong_thing_is_not_caught(facts):
    # The SQL is valid and the number is possible. Only an answer key can catch this one.
    assert check_sql(COUNTED_ORDERS_NOT_UNITS, facts) == []


def reply(sql):
    return stage1.SqlAnswer(plan="", sql=sql).model_dump_json()


def test_model_gets_the_hint_and_can_fix_its_query(con, facts, monkeypatch):
    question, good_sql = stage1.ANSWER_KEY[2]
    replies, seen = [reply(MISSING_JOIN), reply(good_sql)], []

    def fake_model(messages):
        seen.append(messages[-1]["content"])
        return replies.pop(0)

    monkeypatch.setattr(stage2, "ask_model", fake_model)
    outcome = stage2.answer(con, facts, question, "")
    assert len(outcome.rows) == 4 and len(outcome.problems) == 1
    assert "JOIN dim_product ON product_id" in seen[1]


def test_refuses_after_three_bad_tries(con, facts, monkeypatch):
    monkeypatch.setattr(stage2, "ask_model", lambda messages: reply(FAN_OUT))
    outcome = stage2.answer(con, facts, "anything", "")
    assert outcome.rows is None and len(outcome.problems) == 3
