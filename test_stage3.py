"""Checks the exam itself. No Ollama needed.  Run: python -m pytest -q"""
import pytest

import stage1_ask as stage1
import stage3_evaluate as stage3
from build_warehouse import build
from eval_questions import FINAL, PRACTICE
from guardrails import check_result, check_sql, read_facts
from stage2_ask import Outcome


@pytest.fixture(scope="module")
def dbs(tmp_path_factory):
    folder = tmp_path_factory.mktemp("db")
    build(folder / "now.duckdb")
    stage3.build_future(folder / "future.duckdb")
    with stage1.connect(folder / "now.duckdb") as now, stage1.connect(folder / "future.duckdb") as future:
        yield now, future


def done(con, sql):
    return Outcome(sql=sql, rows=stage1.run_sql(con, sql))


def test_no_question_appears_twice():
    questions = [q for q, _ in stage1.ANSWER_KEY] + [q for _, q, _ in PRACTICE + FINAL]
    assert len(questions) == len(set(questions))


def test_every_answer_key_passes_its_own_exam(dbs):
    now, future = dbs
    facts = read_facts(now)
    for _, question, sql in PRACTICE + FINAL:
        if sql:
            outcome = done(now, sql)
            assert check_sql(sql, facts) == [] and check_result(sql, outcome.rows, facts) == [], question
            assert stage3.grade(now, future, outcome, sql) == "right", question


def test_open_ended_date_is_only_right_by_luck(dbs):
    # The real query from Stage 1, Q5: it has a start date but no end date.
    now, future = dbs
    sql = ("SELECT region, COUNT(DISTINCT order_id) FROM fact_sales AS T1 INNER JOIN dim_customer AS T2 "
           "ON T1.customer_id = T2.customer_id WHERE T1.order_date >= '2025-01-01' "
           "AND T1.status = 'Completed' GROUP BY T2.region")
    assert stage3.grade(now, future, done(now, sql), stage1.ANSWER_KEY[4][1]) == "right by luck"


def test_refusing_is_right_only_when_the_data_is_missing(dbs):
    now, future = dbs
    refused, made_up = Outcome(), done(now, "SELECT 1")
    assert stage3.grade(now, future, refused, None) == "right"
    assert stage3.grade(now, future, made_up, None) == "wrong but looks fine"
    assert stage3.grade(now, future, refused, "SELECT 1") == "refused by mistake"
    assert stage3.grade(now, future, made_up, "SELECT 2") == "wrong but looks fine"


def test_v5_stops_before_writing_sql_when_data_is_missing(dbs, monkeypatch):
    now, _ = dbs
    monkeypatch.setattr(stage3, "data_check", lambda *a: stage3.DataCheck(
        needed="cost", reason="no cost column", can_answer=False))
    monkeypatch.setattr(stage3, "answer_v4", lambda *a: pytest.fail("should not write SQL"))
    assert stage3.answer_v5(now, None, "What was our profit?").rows is None
