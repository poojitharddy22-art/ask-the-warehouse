"""Ask the Warehouse, Stage 4: an MCP server, so any AI app can use the warehouse safely.

You do not run this file yourself. An AI app starts it and talks to it.
Test it with:  python stage4_try.py

The AI app writes the SQL. Our guardrails still decide whether it runs.
"""
import time

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

import duckdb

import stage1_ask as stage1
import stage2_ask as stage2
import stage3_improve as stage3
from guardrails import check_dates, check_result, check_shape, check_sql, read_facts
from tracing import save_trace

MAX_ROWS = 100
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

mcp = MCPServer(
    "ask-the-warehouse",
    instructions="Sales warehouse. Call describe_warehouse first, then run_query.",
)


@mcp.tool(annotations=READ_ONLY)
def describe_warehouse() -> str:
    """Get the sales warehouse's tables, columns, allowed values, business rules and known gaps.

    Call this before writing any SQL."""
    with stage1.connect() as con:
        facts = read_facts(con)
        schema = stage1.read_schema(con)
    values = "\n".join(f"- {column}: {', '.join(sorted(facts.values[column]))}"
                       for column in ("status", "region", "category", "product_name"))
    return f"{schema}\n{stage2.CLEARER_RULES}- All prices are in US dollars.\n\nExact text values:\n{values}\n{stage3.NOT_HELD}"


@mcp.tool(annotations=READ_ONLY)
def run_query(question: str, sql: str) -> str:
    """Answer a sales question by running one DuckDB SELECT statement.

    question: the user's question, in their own words.
    sql: one SELECT statement that answers it.
    If the query is rejected, read the reason, fix the SQL and try again.
    If the data is not held, tell the user so. Never estimate it."""
    started = time.perf_counter()
    reply = checked_query(question, sql)
    status = reply.split("\n")[0]
    save_trace("mcp", question, "answered" if status == "OK" else "refused", [
        {"step": "Check and run SQL", "ok": status == "OK", "detail": status, "sql": sql,
         "seconds": round(time.perf_counter() - started, 2)}])
    return reply


def checked_query(question: str, sql: str) -> str:
    gap = stage3.known_gap(question)
    if gap:
        return f"NOT AVAILABLE: this warehouse does not hold {gap}. Tell the user. Do not estimate."

    try:
        with stage1.connect() as con:
            facts = read_facts(con)
            problems = check_sql(sql, facts) or check_shape(sql) or check_dates(sql, question)
            if not problems:
                rows = stage1.run_sql(con, sql)
                columns = [column[0] for column in con.description]
                problems = check_result(sql, rows, facts)
    except duckdb.Error as error:
        problems = [str(error).splitlines()[0]]
    if problems:
        return "REJECTED: " + " ".join(problems)

    lines = [" | ".join(columns)] + [" | ".join(str(value) for value in row) for row in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        lines.append(f"(first {MAX_ROWS} of {len(rows)} rows)")
    return "OK\n" + "\n".join(lines) + f"\n\nSQL used: {' '.join(sql.split())}"


if __name__ == "__main__":
    mcp.run()  # stdio: the app talks to us through this program's input and output
