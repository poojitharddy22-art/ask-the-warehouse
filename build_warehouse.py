"""Ask the Warehouse, Stage 1: create a small practice warehouse.

Run:  python build_warehouse.py
Makes warehouse.duckdb. All data is invented and is the same on every run.
"""
import random
from datetime import date, timedelta
from pathlib import Path

import duckdb

DB_PATH = Path(__file__).with_name("warehouse.duckdb")

# A star schema: one fact table (what happened) and two dimension tables (who, what).
TABLES = """
CREATE TABLE dim_customer (
    customer_id   INTEGER PRIMARY KEY,
    customer_name VARCHAR,
    region        VARCHAR
);
CREATE TABLE dim_product (
    product_id   INTEGER PRIMARY KEY,
    product_name VARCHAR,
    category     VARCHAR
);
CREATE TABLE fact_sales (          -- one row per product in an order, NOT per order
    order_id    INTEGER,
    order_date  DATE,
    customer_id INTEGER,
    product_id  INTEGER,
    quantity    INTEGER,
    unit_price  DECIMAL(10, 2),
    discount    DECIMAL(4, 2),     -- 0.10 means 10% off
    status      VARCHAR            -- Completed, Cancelled or Returned
);
"""

PRODUCTS = [
    ("Oak Desk", "Furniture", 240), ("Reading Chair", "Furniture", 180),
    ("Bookshelf", "Furniture", 130), ("Desk Lamp", "Lighting", 45),
    ("Floor Lamp", "Lighting", 90), ("String Lights", "Lighting", 20),
    ("Chef Pan", "Kitchen", 60), ("Knife Set", "Kitchen", 85),
    ("Mug Set", "Kitchen", 28), ("Wool Rug", "Textiles", 150),
    ("Throw Blanket", "Textiles", 40), ("Cushion Pair", "Textiles", 35),
]
FIRST = ["Maple", "River", "Summit", "Harbor", "Cedar", "Prairie", "Lakeside", "Granite"]
SECOND = ["Hotels", "Offices", "Studios", "Cafes", "Interiors"]
REGIONS = ["North", "South", "East", "West"]


def build(path=DB_PATH) -> None:
    path = Path(path)
    path.unlink(missing_ok=True)  # start fresh each time
    rng = random.Random(7)        # fixed seed: the same "random" data every run

    customers = [(i, f"{a} {b}", rng.choice(REGIONS))
                 for i, (a, b) in enumerate(((a, b) for a in FIRST for b in SECOND), start=1)]
    products = [(i, name, category) for i, (name, category, _) in enumerate(PRODUCTS, start=1)]

    sales = []
    for order_id in range(1001, 2501):
        day = date(2024, 1, 1) + timedelta(days=rng.randrange(731))  # 2024 and 2025
        customer = rng.randint(1, len(customers))
        status = rng.choices(["Completed", "Cancelled", "Returned"], [82, 11, 7])[0]
        for product in rng.sample(range(1, len(PRODUCTS) + 1), rng.randint(1, 4)):
            sales.append((order_id, day, customer, product, rng.randint(1, 6),
                          PRODUCTS[product - 1][2], rng.choice([0, 0, 0, 0.05, 0.10, 0.20]), status))

    with duckdb.connect(str(path)) as con:
        con.execute(TABLES)
        con.executemany("INSERT INTO dim_customer VALUES (?, ?, ?)", customers)
        con.executemany("INSERT INTO dim_product VALUES (?, ?, ?)", products)
        con.executemany("INSERT INTO fact_sales VALUES (?, ?, ?, ?, ?, ?, ?, ?)", sales)


if __name__ == "__main__":
    build()
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        print("Created", DB_PATH.name)
        for table in ("dim_customer", "dim_product", "fact_sales"):
            count = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            print(f"  {table:<13} {count:>5} rows")
