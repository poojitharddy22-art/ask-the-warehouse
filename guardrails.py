"""Ask the Warehouse, Stage 2: checks that decide whether an answer can be trusted.

check_sql()     reads the SQL BEFORE it runs.
check_dates()   checks that a date range has both a start and an end (added in Stage 3).
check_shape()   catches two patterns that are never useful (added in Stage 3).
check_result()  looks at the numbers AFTER it runs.
Each returns a list of problems in plain English. An empty list means "passed".
There is no AI in this file: the model must not mark its own homework.
"""
import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

FACT_TABLE = "fact_sales"


@dataclass
class Facts:
    """What we know is true about the warehouse, read from the database itself."""
    columns: dict[str, set[str]]  # table name -> its columns
    values: dict[str, set[str]]   # text column -> every value it really contains
    ceilings: dict[str, float]    # the largest total that could ever be correct


def read_facts(con) -> Facts:
    columns, values = {}, {}
    for table, column, kind in con.execute(
            "SELECT table_name, column_name, data_type FROM information_schema.columns").fetchall():
        columns.setdefault(table, set()).add(column)
        if kind == "VARCHAR":
            found = con.execute(f'SELECT DISTINCT "{column}" FROM "{table}"').fetchall()
            values[column] = {value for (value,) in found if value is not None}
    # Everything ever sold, before discounts and including cancelled orders.
    # No correct total can be bigger, whatever year or customer the question is about.
    money, units, lines = con.execute(
        f"SELECT SUM(quantity * unit_price), SUM(quantity), COUNT(*) FROM {FACT_TABLE}").fetchone()
    return Facts(columns, values, {"money": float(money), "units": float(units), "rows": float(lines)})


def check_sql(sql: str, facts: Facts) -> list[str]:
    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.SqlglotError as error:
        return [f"The SQL could not be read: {str(error).splitlines()[0]}"]

    # 1. Exactly one statement, and it only reads.
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        return ["Write exactly one SELECT statement and nothing else."]
    tree = statements[0]
    problems = []

    # 2. Only our own tables.
    named_steps = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}  # WITH name AS (...)
    tables = [t for t in tree.find_all(exp.Table) if t.name.lower() not in named_steps]
    for table in tables:
        if table.name.lower() not in facts.columns:
            problems.append(f"'{table.sql()}' is not allowed. Use only: {', '.join(sorted(facts.columns))}.")
    if problems:
        return problems
    used = {table.name.lower() for table in tables}

    # 3. Missing join: a column is used, but the table that holds it is not.
    for name in sorted({c.name.lower() for c in tree.find_all(exp.Column)}):
        homes = {table for table, columns in facts.columns.items() if name in columns}
        if homes and not homes & used:
            home = sorted(homes)[0]
            shared = sorted(facts.columns[home] & facts.columns[FACT_TABLE])
            problems.append(f"Column {name} is in {home}. JOIN {home} ON {', '.join(shared)}.")

    # 4. Fan-out: the fact table twice in one SELECT, or a join with no condition.
    homes_of_fact = [id(t.parent_select) for t in tables if t.name.lower() == FACT_TABLE]
    if len(homes_of_fact) != len(set(homes_of_fact)):
        problems.append(f"{FACT_TABLE} is joined to itself, which multiplies the totals. Use it once.")
    if any(not join.args.get("on") and not join.args.get("using") for join in tree.find_all(exp.Join)):
        problems.append("A join has no ON condition, which pairs every row with every other row. Add ON.")

    # 5. Text values that do not exist, such as 'completed' instead of 'Completed'.
    for test in tree.find_all(exp.EQ, exp.NEQ, exp.In):
        sides = [test.this, *test.expressions] if isinstance(test, exp.In) else [test.this, test.expression]
        column = next((s.name.lower() for s in sides if isinstance(s, exp.Column)), None)
        for side in sides:
            if column in facts.values and isinstance(side, exp.Literal) and side.is_string:
                real = facts.values[column]
                if side.this not in real:
                    same = [v for v in real if v.lower() == side.this.lower()]
                    options = same or sorted(real)[:12]
                    problems.append(f"{column} has no value '{side.this}'. Use: {', '.join(options)}.")
    return problems


def check_dates(sql: str, question: str) -> list[str]:
    """A question about 2024 needs a start AND an end date. "Since 2024" needs only a start."""
    has_start = has_end = False
    for test in sqlglot.parse_one(sql, read="duckdb").find_all(
            exp.EQ, exp.In, exp.Between, exp.GT, exp.GTE, exp.LT, exp.LTE):
        if not any(c.name.lower() == "order_date" for c in test.find_all(exp.Column)):
            continue
        if isinstance(test, (exp.EQ, exp.In, exp.Between)):
            return []  # year = 2024, or BETWEEN two dates: already closed at both ends
        date_on_left = any(c.name.lower() == "order_date" for c in test.this.find_all(exp.Column))
        if isinstance(test, (exp.GT, exp.GTE)) == date_on_left:
            has_start = True
        else:
            has_end = True

    words = question.lower()
    if has_start and not has_end and not re.search(r"\b(since|after|onwards?|so far|until now|to date)\b", words):
        return ["The date filter has a start but no end, so later years are included. Add an end date."]
    if has_end and not has_start and not re.search(r"\b(before|until|up to|earlier|by)\b", words):
        return ["The date filter has an end but no start, so earlier years are included. Add a start date."]
    return []


def check_shape(sql: str) -> list[str]:
    """Two mistakes the database explains badly, or does not notice at all."""
    tree = sqlglot.parse_one(sql, read="duckdb")

    # A blank to fill in later, such as year = ?
    if tree.find(exp.Placeholder, exp.Parameter):
        return ["The SQL contains a placeholder such as ?. Write the real value from the question, "
                "for example 2025."]

    # COUNT(DISTINCT customer_id) ... GROUP BY customer_id is 1 on every row.
    for count in tree.find_all(exp.Count):
        select, inside = count.parent_select, count.this
        group = select.args.get("group") if select else None
        if group and isinstance(inside, exp.Distinct) and len(inside.expressions) == 1:
            counted = inside.expressions[0]
            grouped = {c.name.lower() for c in group.expressions if isinstance(c, exp.Column)}
            if isinstance(counted, exp.Column) and counted.name.lower() in grouped:
                return [f"Counting {counted.name} while grouping by {counted.name} gives 1 on every row. "
                        "Remove the GROUP BY to get one total."]
    return []


def check_result(sql: str, rows: list[tuple], facts: Facts) -> list[str]:
    # 6. Nothing came back.
    if not rows or all(value is None for row in rows for value in row):
        return ["The query matched no data. Check the filters."]

    # 7. A part cannot be bigger than the whole.
    tree = sqlglot.parse_one(sql, read="duckdb")
    for position, output in enumerate(tree.selects):
        kind = None
        for total in output.find_all(exp.Sum):
            names = {c.name.lower() for c in total.find_all(exp.Column)}
            kind = "money" if "unit_price" in names else "units" if names == {"quantity"} else kind
        if kind is None and output.find(exp.Count):
            kind = "rows"
        if kind is None or position >= len(rows[0]):
            continue
        numbers = [float(row[position]) for row in rows
                   if row[position] is not None and not isinstance(row[position], str)]
        if numbers and max(numbers) > facts.ceilings[kind]:
            return [f"{max(numbers):,.2f} is impossible: the whole warehouse only holds "
                    f"{facts.ceilings[kind]:,.2f}. A join is probably repeating rows."]
    return []
