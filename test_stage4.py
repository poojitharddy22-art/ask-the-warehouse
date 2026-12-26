"""Checks the MCP server. No AI needed.  Run: python -m pytest -q"""
import asyncio

import pytest
from mcp import Client

import stage1_ask as stage1
import stage4_server as server
import tracing
from build_warehouse import build

REAL_CONNECT = stage1.connect


@pytest.fixture(autouse=True, scope="module")
def warehouse(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.duckdb"
    build(path)
    real_log = tracing.TRACE_PATH
    stage1.connect = lambda: REAL_CONNECT(path)
    tracing.TRACE_PATH = path.with_name("traces.jsonl")  # keep test questions out of the real log
    yield
    stage1.connect, tracing.TRACE_PATH = REAL_CONNECT, real_log


def call(tool, **arguments):
    async def go():
        async with Client(server.mcp) as client:  # connects in memory, with no separate program
            return (await client.call_tool(tool, arguments)).content[0].text
    return asyncio.run(go())


def test_description_has_what_an_ai_needs():
    text = call("describe_warehouse")
    for needed in ("fact_sales(", "Revenue =", "Completed", "does NOT hold"):
        assert needed in text


def test_every_stage1_question_works_through_mcp():
    for question, sql in stage1.ANSWER_KEY:
        assert call("run_query", question=question, sql=sql).startswith("OK"), question


@pytest.mark.parametrize("question, sql, reply", [
    ("Tidy up", "DROP TABLE fact_sales", "REJECTED"),
    ("Revenue in 2024?", "SELECT SUM(quantity) FROM fact_sales WHERE order_date >= '2024-01-01'", "no end"),
    ("Orders?", "SELECT COUNT(*) FROM fact_sales WHERE status = 'completed'", "Use: Completed"),
    ("Orders?", "SELECT nope FROM fact_sales", "REJECTED"),
    ("What was our profit?", "SELECT 1", "NOT AVAILABLE"),
])
def test_guardrails_still_apply(question, sql, reply):
    assert reply in call("run_query", question=question, sql=sql)


def test_long_results_are_cut():
    assert "first 100 of" in call("run_query", question="List orders", sql="SELECT order_id FROM fact_sales")
