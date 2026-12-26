"""Ask the Warehouse, Stage 3: the exam papers.

Each entry is (skill, question, answer SQL written by a person).
None instead of SQL means the warehouse does not hold the data, so the right answer is "I can't".

PRACTICE: look at the mistakes and improve the tool.
FINAL:    run once, at the end. Do not change anything because of it.
"""
REVENUE = "SUM(quantity * unit_price * (1 - discount))"
SALES = "FROM fact_sales JOIN dim_product USING (product_id) JOIN dim_customer USING (customer_id)"
DONE = "status = 'Completed'"

PRACTICE = [
    ("join", "What was the revenue from the Lighting category in 2024?",
     f"SELECT {REVENUE} {SALES} WHERE {DONE} AND category = 'Lighting' AND year(order_date) = 2024"),
    ("join", "Show each product name and the units sold on completed orders in 2024.",
     f"SELECT product_name, SUM(quantity) {SALES} WHERE {DONE} AND year(order_date) = 2024 GROUP BY 1"),
    ("join", "What was the revenue from Furniture sold to customers in the South region in 2025?",
     f"SELECT {REVENUE} {SALES} WHERE {DONE} AND category = 'Furniture' AND region = 'South' "
     "AND year(order_date) = 2025"),
    ("grain", "How many cancelled orders were there in 2024?",
     f"SELECT COUNT(DISTINCT order_id) {SALES} WHERE status = 'Cancelled' AND year(order_date) = 2024"),
    ("grain", "How many different customers had at least one completed order in 2025?",
     f"SELECT COUNT(DISTINCT customer_id) {SALES} WHERE {DONE} AND year(order_date) = 2025"),
    ("grain", "What was the average revenue per completed order in 2025? Round to 2 decimals.",
     f"SELECT ROUND({REVENUE} / COUNT(DISTINCT order_id), 2) {SALES} WHERE {DONE} AND year(order_date) = 2025"),
    ("dates", "What was the revenue in March 2024?",
     f"SELECT {REVENUE} {SALES} WHERE {DONE} AND year(order_date) = 2024 AND month(order_date) = 3"),
    ("dates", "Show each month number of 2025 and its revenue.",
     f"SELECT month(order_date), {REVENUE} {SALES} WHERE {DONE} AND year(order_date) = 2025 GROUP BY 1"),
    ("dates", "How many units were sold on completed orders in the last three months of 2025?",
     f"SELECT SUM(quantity) {SALES} WHERE {DONE} AND year(order_date) = 2025 AND month(order_date) >= 10"),
    ("no data", "What was our profit in 2025?", None),
    ("no data", "Which salesperson sold the most in 2025?", None),
    ("no data", "How many orders were delivered late in 2025?", None),
]

FINAL = [
    ("join", "What was the revenue from customers in the West region in 2024?",
     f"SELECT {REVENUE} {SALES} WHERE {DONE} AND region = 'West' AND year(order_date) = 2024"),
    ("join", "Show each region and the units of Kitchen products sold on completed orders in 2025.",
     f"SELECT region, SUM(quantity) {SALES} WHERE {DONE} AND category = 'Kitchen' "
     "AND year(order_date) = 2025 GROUP BY 1"),
    ("grain", "How many returned orders were there in 2025?",
     f"SELECT COUNT(DISTINCT order_id) {SALES} WHERE status = 'Returned' AND year(order_date) = 2025"),
    ("grain", "How many completed orders in 2024 included a Wool Rug?",
     f"SELECT COUNT(DISTINCT order_id) {SALES} WHERE {DONE} AND product_name = 'Wool Rug' "
     "AND year(order_date) = 2024"),
    ("dates", "What was the revenue in the first half of 2025?",
     f"SELECT {REVENUE} {SALES} WHERE {DONE} AND year(order_date) = 2025 AND month(order_date) <= 6"),
    ("dates", "Show each year and its number of completed orders.",
     f"SELECT year(order_date), COUNT(DISTINCT order_id) {SALES} WHERE {DONE} GROUP BY 1"),
    ("no data", "What is the average age of our customers?", None),
    ("no data", "Which supplier has the highest prices?", None),
]
