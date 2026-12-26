"""Ask the Warehouse, Stage 3 part 2: V6 and V7 fix what the practice questions found.

Run:  python stage3_improve.py            (V7 on the practice and Stage 1 questions)
      python stage3_improve.py --final    (V7 on the final questions, once, when you are done fixing)
"""
import re
import sys
import time

import stage1_ask as stage1
import stage2_ask as stage2
import stage3_evaluate as stage3
from build_warehouse import DB_PATH
from eval_questions import FINAL, PRACTICE
from guardrails import read_facts

RUNS = 3

# Found with the practice questions. In a real job, the data owner writes this list.
NOT_HELD = """
This warehouse does NOT hold:
- Costs, so profit and margin cannot be calculated. Revenue is not profit.
- Salespeople or other staff. Customers are not salespeople.
- Delivery or shipping dates. order_date is only the day the order was placed.
"""


def answer_v6(con, facts, question):
    try:
        check = stage3.data_check(question, stage1.read_schema(con), stage2.CLEARER_RULES + NOT_HELD)
        if not check.can_answer:
            return stage2.Outcome(problems=[f"No data for this: {check.reason}"])
    except ValueError:  # unreadable reply: carry on, the other checks still apply
        pass
    return stage2.answer(con, facts, question, stage2.CLEARER_RULES, dates=True)


# V7: the same list as code. A prompt is a request; this is a guarantee.
NOT_HELD_WORDS = {
    "costs, so profit cannot be calculated": r"profits?|profitab\w+|margins?",
    "salespeople or staff": r"sales ?(person|people|man|men|woman|women|reps?)|employees?|staff",
    "delivery or shipping dates": r"deliver\w*|shipped|shipping|shipments?",
}


def known_gap(question: str) -> str | None:
    for missing, words in NOT_HELD_WORDS.items():
        if re.search(rf"\b({words})\b", question, re.IGNORECASE):
            return missing
    return None


def answer_v7(con, facts, question):
    gap = known_gap(question)
    if gap:  # no model needed, so the decision is the same every time
        reason = f"This warehouse does not hold {gap}."
        return stage2.Outcome(problems=[reason], steps=[
            {"step": "Known gaps", "ok": False, "detail": reason, "sql": "", "seconds": 0.0}])

    started = time.perf_counter()
    try:  # gaps nobody listed still depend on the model's own check
        check = stage3.data_check(question, stage1.read_schema(con), stage2.CLEARER_RULES + NOT_HELD)
        ok, detail = check.can_answer, check.reason
    except ValueError:
        ok, detail = True, "The check gave an unreadable reply, so it was skipped."
    step = {"step": "Is the data there?", "ok": ok, "detail": detail, "sql": "",
            "seconds": round(time.perf_counter() - started, 2)}
    if not ok:
        return stage2.Outcome(problems=[f"No data for this: {detail}"], steps=[step])

    outcome = stage2.answer(con, facts, question, stage2.CLEARER_RULES, dates=True, shape=True)
    outcome.steps.insert(0, step)
    return outcome


def ready_for_final(practice: list[list[str]], old_six: list[list[str]]) -> bool:
    """The rule we set before seeing the scores. V6 was right every time on 10 of 12."""
    steady = sum(set(grades) == {"right"} for grades in practice)
    refused = sum(grades.count("refused by mistake") for grades in practice)
    return steady >= 10 and refused == 0 and all(set(grades) == {"right"} for grades in old_six)


def repeat(con, future, name, answer, questions, runs) -> list[list[str]]:
    """Ask every question several times. Returns the grades for each question."""
    print(f"\n=== {name}: {len(questions)} questions, {runs} run(s) ===")
    facts, table = read_facts(con), []
    for number, (skill, question, key_sql) in enumerate(questions, start=1):
        grades, shown = [], set()
        print(f"\nQ{number}. [{skill}] {question}")
        for _ in range(runs):
            outcome = answer(con, facts, question)
            grade = stage3.grade(con, future, outcome, key_sql)
            grades.append(grade)
            if grade != "right" and grade not in shown:  # show each kind of mistake once
                shown.add(grade)
                print(f"  {grade.upper()}: {'refused' if outcome.rows is None else stage1.show(outcome.rows)}")
                print("    SQL:     ", " ".join(outcome.sql.split()) or "none")
                for problem in outcome.problems:
                    print("    Rejected:", problem)
        print(f"  Right in {grades.count('right')} of {runs}")
        table.append(grades)
    return table


def report(name: str, questions, table: list[list[str]]) -> None:
    runs, everything = len(table[0]), [grade for grades in table for grade in grades]
    per_run = [sum(grades[run] == "right" for grades in table) for run in range(runs)]
    steady = [set(grades) == {"right"} for grades in table]
    print(f"\n{name}")
    print(f"  Score in each run: {', '.join(f'{n}/{len(table)}' for n in per_run)}")
    print(f"  Right every time:  {sum(steady)}/{len(table)}")
    print("  Answers that were " + " | ".join(f"{label}: {everything.count(label)}" for label in stage3.LABELS[1:]))
    skills = list(dict.fromkeys(skill for skill, _, _ in questions))
    print("  Right every time, by skill: " + " | ".join(
        f"{skill} {sum(ok for ok, q in zip(steady, questions) if q[0] == skill)}"
        f"/{sum(q[0] == skill for q in questions)}" for skill in skills))


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit("No warehouse yet. Run this first: python build_warehouse.py")
    stage3.build_future()
    con, future = stage1.connect(), stage1.connect(stage3.FUTURE_DB)

    if "--final" in sys.argv:
        plan = [("V7 on FINAL questions", answer_v7, FINAL, RUNS)]
    else:
        old_six = [("stage 1", question, sql) for question, sql in stage1.ANSWER_KEY]
        plan = [("V7 on practice questions", answer_v7, PRACTICE, RUNS),
                ("V7 on the six Stage 1 questions", answer_v7, old_six, 1)]
    results = [(name, questions, repeat(con, future, name, answer, questions, runs))
               for name, answer, questions, runs in plan]
    print("\n" + "=" * 60)
    for name, questions, table in results:
        report(name, questions, table)
    if "--final" not in sys.argv:
        ready = ready_for_final(results[0][2], results[1][2])
        print("\nREADY FOR THE FINAL SET:", "YES" if ready else "NO, fix the mistakes above first")


if __name__ == "__main__":
    try:
        main()
    except ConnectionError:
        raise SystemExit("\nCould not reach Ollama. Open the Ollama app, then try again.")
