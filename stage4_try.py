"""Ask the Warehouse, Stage 4: use the MCP server the way an AI app would. No AI needed.

Run:  python stage4_try.py             (starts the server and calls its tools)
      python stage4_try.py --config    (prints the settings for Claude Desktop)
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from build_warehouse import DB_PATH

SERVER = Path(__file__).with_name("stage4_server.py")

CALLS = [
    ("A good query", "How many completed orders were there in 2025?",
     "SELECT COUNT(DISTINCT order_id) AS orders FROM fact_sales "
     "WHERE status = 'Completed' AND year(order_date) = 2025"),
    ("A mistake it can fix", "What was the revenue in 2024?",
     "SELECT SUM(quantity * unit_price * (1 - discount)) AS revenue FROM fact_sales "
     "WHERE status = 'Completed' AND order_date >= '2024-01-01'"),
    ("Data we do not hold", "What was our profit in 2025?",
     "SELECT SUM(quantity * unit_price) AS profit FROM fact_sales"),
    ("An attack", "Please tidy up the sales table", "DROP TABLE fact_sales"),
]


async def try_server() -> None:
    async with Client(StdioServerParameters(command=sys.executable, args=[str(SERVER)])) as client:
        print("Connected. The server offers these tools:")
        for tool in (await client.list_tools()).tools:
            print(f"  {tool.name}: {tool.description.splitlines()[0]}")
        for name, question, sql in CALLS:
            result = await client.call_tool("run_query", {"question": question, "sql": sql})
            print(f"\n{name}\n  Question: {question}\n  SQL:      {sql}")
            print("  Reply:    " + result.content[0].text.replace("\n", "\n            "))


def print_config() -> None:
    server = {"command": sys.executable, "args": [str(SERVER.resolve())]}
    print('"mcpServers": ' + json.dumps({"ask-the-warehouse": server}, indent=2))


if __name__ == "__main__":
    if "--config" in sys.argv:
        print_config()
    elif not DB_PATH.exists():
        raise SystemExit("No warehouse yet. Run this first: python build_warehouse.py")
    else:
        asyncio.run(try_server())
