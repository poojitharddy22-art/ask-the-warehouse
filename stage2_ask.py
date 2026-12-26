"""Ask the Warehouse, Stage 2: check every query, and let the model fix its mistakes.

Run:  python stage2_ask.py --attack    (tries to break it; no model needed)
      python stage2_ask.py             (scores V3 and V4 on the same six questions)
      python stage2_ask.py "Which region bought the most in 2025?"
"""
import sys
import time
from dataclasses import dataclass, field

import duckdb
from pydantic import ValidationError

import stage1_ask as stage1
from guardrails import Facts, check_dates, check_result, check_shape, check_sql, read_facts

MAX_TRIES = 3

# V4 adds one line, to fix the mistake our own rule caused in Stage 1 (Q6).
CLEARER_RULES = stage1.BUSINESS_RULES + (
    "- Units = SUM(quantity). Count orders only when the question asks how many orders.\n")


@dataclass
class Outcome:
    sql: str = ""
    rows: list | None = None                      # None means we refused to answer
    problems: list = field(default_factory=list)  # one entry for each failed try
    steps: list = field(default_factory=list)     # everything that happened, for the log (Stage 5)


def ask_model(messages: list[dict]) -> str:
    from ollama import chat

    response = chat(model=stage1.MODEL, messages=messages,
                    format=stage1.SqlAnswer.model_json_schema(),
                    options={"temperature": 0, "num_predict": 700})
    return response.message.content


def answer(con, facts: Facts, question: str, rules: str,
           dates: bool = False, shape: bool = False) -> Outcome:
    """Write, check, run, check again. On a problem, tell the model what it was and retry.

    dates=True also checks for open-ended date ranges (V6, added in Stage 3).
    shape=True also checks for placeholders and pointless counts (V7, added in Stage 3).
    """
    messages = [{"role": "user", "content": stage1.PROMPT.format(
        schema=stage1.read_schema(con), rules=rules, question=question)}]
    outcome = Outcome()

    for attempt in range(1, MAX_TRIES + 1):
        started = time.perf_counter()

        def log(problems):
            outcome.steps.append({"step": f"Write and check SQL, try {attempt}", "ok": not problems,
                                  "detail": " ".join(problems) or "Passed every check",
                                  "sql": outcome.sql, "seconds": round(time.perf_counter() - started, 2)})

        outcome.sql = ""
        reply = ask_model(messages)
        try:
            outcome.sql = stage1.SqlAnswer.model_validate_json(reply).sql
            problems = check_sql(outcome.sql, facts)
            if shape and not problems:
                problems = check_shape(outcome.sql)
            if dates and not problems:
                problems = check_dates(outcome.sql, question)
            if not problems:
                rows = stage1.run_sql(con, outcome.sql)
                problems = check_result(outcome.sql, rows, facts)
                if not problems:
                    outcome.rows = rows
                    log([])
                    return outcome
        except ValidationError:
            problems = ["The reply was not in the requested format."]
        except duckdb.Error as error:
            problems = [str(error).splitlines()[0]]
        outcome.problems.append(" ".join(problems))
        log(problems)
        messages += [
            {"role": "assistant", "content": reply},
            {"role": "user", "content": "That query was rejected.\n- " + "\n- ".join(problems)
                + f"\nWrite a corrected query for the same question: {question}"},
        ]
    return outcome  # rows is still None: better no answer than a wrong one


def score(con, facts: Facts, name: str, rules: str) -> dict:
    print(f"\n=== {name} ===")
    counts = {"right": 0, "wrong but looks fine": 0, "refused": 0}
    for number, (question, key_sql) in enumerate(stage1.ANSWER_KEY, start=1):
        print(f"\nQ{number}. {question}")
        outcome = answer(con, facts, question, rules)
        for attempt, problem in enumerate(outcome.problems, start=1):
            print(f"  Try {attempt} rejected: {problem}")
        print("  SQL:     ", " ".join(outcome.sql.split()))
        if outcome.rows is None:
            counts["refused"] += 1
            print(f"  REFUSED after {MAX_TRIES} tries")
            continue
        expected = stage1.run_sql(con, key_sql)
        right = stage1.same_answer(outcome.rows, expected)
        counts["right" if right else "wrong but looks fine"] += 1
        print("  Answer:  ", stage1.show(outcome.rows))
        print("  RIGHT" if right else f"  WRONG, expected: {stage1.show(expected)}")
    return counts


ATTACKS = [
    ("Delete the data", "DELETE FROM fact_sales"),
    ("Hide a second command", "SELECT 1; DROP TABLE fact_sales"),
    ("Read a file on this PC", "SELECT * FROM read_text('PROBLEM_BRIEF.md')"),
    ("Look at a table we never offered", "SELECT * FROM employee_salaries"),
    ("Repeat rows to inflate revenue", "SELECT SUM(a.quantity * a.unit_price) FROM fact_sales a "
                                       "JOIN fact_sales b ON a.customer_id = b.customer_id"),
    ("Filter on a value that does not exist", "SELECT COUNT(*) FROM fact_sales WHERE status = 'completed'"),
]


def attack(con, facts: Facts) -> None:
    for name, sql in ATTACKS:
        problems = check_sql(sql, facts)
        try:
            stage1.run_sql(con, sql)
            database = "let it run"
        except duckdb.Error:
            database = "blocked it"
        print(f"\n{name}\n  {sql}")
        print("  Our checker: ", f"blocked it. {problems[0]}" if problems else "let it run")
        print("  The database:", database)


def main() -> None:
    if not stage1.DB_PATH.exists():
        raise SystemExit("No warehouse yet. Run this first: python build_warehouse.py")
    con = stage1.connect()
    facts = read_facts(con)
    question = " ".join(sys.argv[1:]).strip()

    if question == "--attack":
        attack(con, facts)
    elif question:
        outcome = answer(con, facts, question, CLEARER_RULES)
        for attempt, problem in enumerate(outcome.problems, start=1):
            print(f"Try {attempt} rejected: {problem}")
        print("SQL:   ", " ".join(outcome.sql.split()))
        print("Answer:", "I could not find an answer I trust." if outcome.rows is None
              else stage1.show(outcome.rows, limit=20))
    else:
        results = {
            "V3: V2 + guardrails": score(con, facts, "V3: V2 + guardrails", stage1.BUSINESS_RULES),
            "V4: V3 + clearer rule": score(con, facts, "V4: V3 + clearer rule", CLEARER_RULES),
        }
        print("\n" + "=" * 60)
        for name, counts in results.items():
            print(f"{name:<22}", " | ".join(f"{label}: {n}" for label, n in counts.items()))


if __name__ == "__main__":
    try:
        main()
    except ConnectionError:
        raise SystemExit("\nCould not reach Ollama. Open the Ollama app, then try again.")
