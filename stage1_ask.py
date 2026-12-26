"""Ask the Warehouse, Stage 1: turn questions into SQL, run it, and score the answers.

Run:  python build_warehouse.py     (once)
      python stage1_ask.py          (scores V1 and V2 on six questions)
      python stage1_ask.py "Which region bought the most in 2025?"
Needs: Ollama running, `ollama pull llama3.1:8b`
"""
import math
import sys
import threading

import duckdb
from pydantic import BaseModel, Field, ValidationError

from build_warehouse import DB_PATH

MODEL = "llama3.1:8b"
TIME_LIMIT_SECONDS = 10


# 1. THE SHAPE we want back. The model writes the plan first, then the SQL.
class SqlAnswer(BaseModel):
    plan: str = Field(description="One or two sentences: which tables, filters and formula.")
    sql: str = Field(description="One DuckDB SELECT statement.")


# 2. THE BUSINESS RULES. The table names alone cannot tell the model any of this.
BUSINESS_RULES = """
Business rules:
- Revenue = SUM(quantity * unit_price * (1 - discount)), counting only rows where status = 'Completed'.
- status is one of: 'Completed', 'Cancelled', 'Returned'.
- fact_sales has one row per product in an order. To count orders, use COUNT(DISTINCT order_id).
"""

PROMPT = """You write DuckDB SQL for a sales warehouse.
Return one SELECT statement that answers the question.
Use only these tables and columns. Return only the columns the question asks for.

{schema}
{rules}
Question: {question}
"""

# 3. THE ANSWER KEY: each question has SQL written by a person, never by the model.
REVENUE = "SUM(quantity * unit_price * (1 - discount))"
DONE_2025 = "status = 'Completed' AND year(order_date) = 2025"
ANSWER_KEY = [
    ("What was the total revenue in 2025?",
     f"SELECT {REVENUE} FROM fact_sales WHERE {DONE_2025}"),
    ("How many completed orders were there in 2025?",
     f"SELECT COUNT(DISTINCT order_id) FROM fact_sales WHERE {DONE_2025}"),
    ("Show each product category and its revenue in 2025.",
     f"SELECT category, {REVENUE} FROM fact_sales JOIN dim_product USING (product_id) "
     f"WHERE {DONE_2025} GROUP BY category"),
    ("Show the names and revenue of the top 3 customers by revenue in 2025.",
     f"SELECT customer_name, {REVENUE} AS revenue FROM fact_sales JOIN dim_customer USING (customer_id) "
     f"WHERE {DONE_2025} GROUP BY customer_id, customer_name ORDER BY revenue DESC LIMIT 3"),
    ("Show each region and its number of completed orders in 2025.",
     f"SELECT region, COUNT(DISTINCT order_id) FROM fact_sales JOIN dim_customer USING (customer_id) "
     f"WHERE {DONE_2025} GROUP BY region"),
    ("How many units of the Desk Lamp were on cancelled orders in 2025?",
     "SELECT SUM(quantity) FROM fact_sales JOIN dim_product USING (product_id) "
     "WHERE product_name = 'Desk Lamp' AND status = 'Cancelled' AND year(order_date) = 2025"),
]


def connect(path=DB_PATH):
    """Open the warehouse so a query can read our tables and nothing else."""
    return duckdb.connect(str(path), read_only=True, config={
        "enable_external_access": "false",  # no reading or writing other files on this PC
        "lock_configuration": "true",       # a query cannot switch these settings back
    })


def read_schema(con) -> str:
    """Describe the tables from the database itself, so the prompt never goes out of date."""
    rows = con.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "ORDER BY table_name, ordinal_position").fetchall()
    tables = {}
    for table, column, kind in rows:
        tables.setdefault(table, []).append(f"{column} {kind}")
    return "\n".join(f"{table}({', '.join(columns)})" for table, columns in tables.items())


def write_sql(question: str, schema: str, rules: str) -> SqlAnswer:
    from ollama import chat

    response = chat(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT.format(
            schema=schema, rules=rules, question=question)}],
        format=SqlAnswer.model_json_schema(),            # forces the shape
        options={"temperature": 0, "num_predict": 700},  # repeatable, and cannot ramble forever
    )
    return SqlAnswer.model_validate_json(response.message.content)


def run_sql(con, sql: str) -> list[tuple]:
    """Run a query, and stop it if it takes too long."""
    timer = threading.Timer(TIME_LIMIT_SECONDS, con.interrupt)
    timer.start()
    try:
        return con.execute(sql).fetchall()
    finally:
        timer.cancel()


def same_answer(got: list[tuple], expected: list[tuple]) -> bool:
    """Compare results, not SQL text. Row order is ignored and a cent of rounding is allowed."""
    def key(row):
        # Text first, so rows line up even when numbers differ by a cent.
        return ([v for v in row if isinstance(v, str)],
                [float(v) for v in row if v is not None and not isinstance(v, str) and hasattr(v, "__float__")])

    def close(a, b):
        if hasattr(a, "__float__") and hasattr(b, "__float__"):
            return math.isclose(float(a), float(b), abs_tol=0.011)
        return a == b

    if len(got) != len(expected):
        return False
    return all(len(a) == len(b) and all(close(x, y) for x, y in zip(a, b))
               for a, b in zip(sorted(got, key=key), sorted(expected, key=key)))


def show(rows: list[tuple], limit: int = 5) -> str:
    text = "; ".join(", ".join(f"{v:,.2f}" if hasattr(v, "quantize") or isinstance(v, float)
                               else str(v) for v in row) for row in rows[:limit])
    return (text or "no rows") + (f" ... ({len(rows)} rows)" if len(rows) > limit else "")


def score(con, name: str, rules: str) -> dict:
    """Ask all six questions and sort the answers into right, silently wrong, and failed."""
    print(f"\n=== {name} ===")
    schema = read_schema(con)
    counts = {"right": 0, "wrong but looks fine": 0, "failed with an error": 0}
    for number, (question, key_sql) in enumerate(ANSWER_KEY, start=1):
        expected = run_sql(con, key_sql)
        print(f"\nQ{number}. {question}")
        try:
            answer = write_sql(question, schema, rules)
            print("  SQL:     ", " ".join(answer.sql.split()))
            got = run_sql(con, answer.sql)
        except (duckdb.Error, ValidationError) as error:
            counts["failed with an error"] += 1
            print("  FAILED:  ", str(error).splitlines()[0])
            continue
        right = same_answer(got, expected)
        counts["right" if right else "wrong but looks fine"] += 1
        print("  Answer:  ", show(got))
        print("  RIGHT" if right else f"  WRONG, expected: {show(expected)}")
    return counts


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit("No warehouse yet. Run this first: python build_warehouse.py")
    con = connect()

    question = " ".join(sys.argv[1:]).strip()
    if question:
        answer = write_sql(question, read_schema(con), BUSINESS_RULES)
        print("\nPlan:  ", answer.plan)
        print("SQL:   ", " ".join(answer.sql.split()))
        print("Answer:", show(run_sql(con, answer.sql), limit=20))
        return

    results = {
        "V1: tables only": score(con, "V1: tables only", rules=""),
        "V2: tables + rules": score(con, "V2: tables + business rules", BUSINESS_RULES),
    }
    print("\n" + "=" * 60)
    for name, counts in results.items():
        print(f"{name:<20}", " | ".join(f"{label}: {n}" for label, n in counts.items()))


if __name__ == "__main__":
    try:
        main()
    except (duckdb.Error, ValidationError) as error:
        raise SystemExit(f"\nThat query did not work: {str(error).splitlines()[0]}")
    except ConnectionError:
        raise SystemExit("\nCould not reach Ollama. Open the Ollama app, then try again.")
