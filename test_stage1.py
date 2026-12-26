"""Checks the code around the model. No Ollama needed.  Run: python -m pytest -q"""
from decimal import Decimal

import duckdb
import pytest

import stage1_ask as s
from build_warehouse import build


@pytest.fixture
def con(tmp_path):
    path = tmp_path / "test.duckdb"
    build(path)
    with s.connect(path) as connection:
        yield connection


@pytest.mark.parametrize("sql", [
    "DELETE FROM fact_sales",
    "DROP TABLE fact_sales",
    "COPY fact_sales TO 'stolen.csv'",
    "SELECT * FROM read_text('build_warehouse.py')",
    "SET enable_external_access = true",
])
def test_harmful_sql_is_blocked(con, sql):
    with pytest.raises(duckdb.Error):
        s.run_sql(con, sql)


def test_slow_query_is_stopped(con, monkeypatch):
    monkeypatch.setattr(s, "TIME_LIMIT_SECONDS", 0.5)
    with pytest.raises(duckdb.InterruptException):
        s.run_sql(con, "SELECT sum(a.range * b.range) FROM range(10000000) a, range(10000000) b")


def test_answer_key_runs_and_returns_values(con):
    for _, sql in s.ANSWER_KEY:
        rows = s.run_sql(con, sql)
        assert rows and all(value is not None for row in rows for value in row)


def test_same_answer():
    assert s.same_answer([("B", 2.0), ("A", 1.001)], [("A", Decimal("1.00")), ("B", Decimal("2.00"))])
    assert not s.same_answer([(100,)], [(90,)])
    assert not s.same_answer([("A", 1)], [("A", 1), ("B", 2)])
    assert not s.same_answer([(None,)], [(5,)])


def test_scoring_sorts_answers_into_three_groups(con, monkeypatch):
    key = dict(s.ANSWER_KEY)
    questions = list(key)

    def fake_model(question, schema, rules):
        if question == questions[0]:   # forgets discounts and cancelled orders
            sql = "SELECT SUM(quantity * unit_price) FROM fact_sales WHERE year(order_date) = 2025"
        elif question == questions[1]:
            sql = "SELECT nope FROM fact_sales"
        else:
            sql = key[question]
        return s.SqlAnswer(plan="", sql=sql)

    monkeypatch.setattr(s, "write_sql", fake_model)
    assert s.score(con, "test", "") == {
        "right": 4, "wrong but looks fine": 1, "failed with an error": 1}
