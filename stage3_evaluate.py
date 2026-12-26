"""Ask the Warehouse, Stage 3: test on questions the tool has never seen.

Run:  python stage3_evaluate.py            (practice questions, V4 against V5)
      python stage3_evaluate.py --final    (final questions: once, after all fixes)
"""
import sys

import duckdb
from pydantic import BaseModel, Field

import stage1_ask as stage1
import stage2_ask as stage2
from build_warehouse import DB_PATH, build
from eval_questions import FINAL, PRACTICE
from guardrails import read_facts

FUTURE_DB = DB_PATH.with_name("warehouse_future.duckdb")
LABELS = ("right", "right by luck", "wrong but looks fine", "refused by mistake")


# V5's new step: before writing SQL, decide whether the data is there at all.
class DataCheck(BaseModel):
    needed: str = Field(description="The facts the question needs, in a few words.")
    reason: str = Field(description="Which columns hold those facts, or which fact has no column.")
    can_answer: bool = Field(description="true if every needed fact has a column, otherwise false.")


DATA_CHECK_PROMPT = """Decide whether this sales warehouse holds the data needed to answer a question.
Do not write SQL. Revenue, units, orders, averages and counts can be calculated from the columns.
Answer false only if a needed fact has no column at all.

{schema}
{rules}
Question: {question}
"""


def data_check(question: str, schema: str, rules: str) -> DataCheck:
    from ollama import chat

    response = chat(
        model=stage1.MODEL,
        messages=[{"role": "user", "content": DATA_CHECK_PROMPT.format(
            schema=schema, rules=rules, question=question)}],
        format=DataCheck.model_json_schema(),
        options={"temperature": 0, "num_predict": 300},
    )
    return DataCheck.model_validate_json(response.message.content)


def answer_v4(con, facts, question):
    return stage2.answer(con, facts, question, stage2.CLEARER_RULES)


def answer_v5(con, facts, question):
    try:
        check = data_check(question, stage1.read_schema(con), stage2.CLEARER_RULES)
    except ValueError:  # unreadable reply: carry on, the Stage 2 checks still apply
        return answer_v4(con, facts, question)
    if not check.can_answer:
        return stage2.Outcome(problems=[f"No data for this: {check.reason}"])
    return answer_v4(con, facts, question)


def build_future(path=FUTURE_DB) -> None:
    """The same warehouse two years later: 2024's orders are repeated in 2026 as new orders."""
    build(path)
    with duckdb.connect(str(path)) as con:
        con.execute("""INSERT INTO fact_sales
            SELECT order_id + 100000, order_date + INTERVAL 2 YEAR, customer_id, product_id,
                   quantity, unit_price, discount, status
            FROM fact_sales WHERE year(order_date) = 2024""")


def grade(con, future, outcome, key_sql) -> str:
    """Put one outcome into one of the four LABELS."""
    if key_sql is None:  # the right move is to refuse
        return "right" if outcome.rows is None else "wrong but looks fine"
    if outcome.rows is None:
        return "refused by mistake"
    if not stage1.same_answer(outcome.rows, stage1.run_sql(con, key_sql)):
        return "wrong but looks fine"
    try:  # same SQL, newer data: does it still give the right answer?
        later = stage1.run_sql(future, outcome.sql)
    except duckdb.Error:
        return "right by luck"
    return "right" if stage1.same_answer(later, stage1.run_sql(future, key_sql)) else "right by luck"


def evaluate(con, future, name, answer, questions) -> list[tuple[str, str]]:
    print(f"\n=== {name} ===")
    facts, grades = read_facts(con), []
    for number, (skill, question, key_sql) in enumerate(questions, start=1):
        print(f"\nQ{number}. [{skill}] {question}")
        outcome = answer(con, facts, question)
        for attempt, problem in enumerate(outcome.problems, start=1):
            print(f"  Rejected {attempt}: {problem}")
        if outcome.sql:
            print("  SQL:     ", " ".join(outcome.sql.split()))
        print("  Answer:  ", "refused" if outcome.rows is None else stage1.show(outcome.rows))
        result = grade(con, future, outcome, key_sql)
        grades.append((skill, result))
        print(f"  {result.upper()}")
        if result in ("wrong but looks fine", "refused by mistake"):
            print("  Expected:", "refuse, the data is not there" if key_sql is None
                  else stage1.show(stage1.run_sql(con, key_sql)))
    return grades


def report(name: str, grades: list[tuple[str, str]]) -> None:
    results = [result for _, result in grades]
    print(f"\n{name}: {results.count('right')}/{len(results)} right")
    print("  " + " | ".join(f"{label}: {results.count(label)}" for label in LABELS[1:]))
    skills = list(dict.fromkeys(skill for skill, _ in grades))
    print("  By skill: " + " | ".join(
        f"{skill} {grades.count((skill, 'right'))}/{sum(s == skill for s, _ in grades)}" for skill in skills))


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit("No warehouse yet. Run this first: python build_warehouse.py")
    build_future()
    con, future = stage1.connect(), stage1.connect(FUTURE_DB)

    if "--final" in sys.argv:
        runs = [("V5 on FINAL questions", answer_v5, FINAL)]
    else:
        runs = [("V4: guardrails + clearer rule", answer_v4, PRACTICE),
                ("V5: V4 + data check", answer_v5, PRACTICE)]
    all_grades = [(name, evaluate(con, future, name, answer, questions)) for name, answer, questions in runs]
    print("\n" + "=" * 60)
    for name, grades in all_grades:
        report(name, grades)


if __name__ == "__main__":
    try:
        main()
    except ConnectionError:
        raise SystemExit("\nCould not reach Ollama. Open the Ollama app, then try again.")
