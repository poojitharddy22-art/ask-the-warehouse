# Ask the Warehouse

Ask a sales question in plain English and get an answer you can check, or a clear "I can't answer that".

**The AI writes the SQL. Python decides whether it runs.**

![Question screen](images/app.png)

> Practice project. The customer scenario and all data are invented. See [PROBLEM_BRIEF.md](PROBLEM_BRIEF.md).

## The problem

Business teams wait days for simple numbers. AI can write the SQL, but a query can run perfectly and still be wrong. In this warehouse, forgetting discounts and cancelled or returned orders turns $460,093 of 2025 revenue into $590,501, with no error message.

## Results

Tested with `llama3.1:8b` running locally.

**On 8 unseen questions, asked 3 times each: 7 of 8 right every time, 23 of 24 answers correct, no good question refused.**

How it got there, on the six questions used while building:

| Version | Right | Wrong but looks fine | Error or refused |
|---|---|---|---|
| V1: table names only | 0/6 | 3 | 3 |
| V2: + business rules | 3/6 | 2 | 1 |
| V3: + guardrails | 5/6 | 1 | 0 |
| V4: + clearer rule | 6/6 | 0 | 0 |

Six familiar questions prove little, so V5 to V7 were improved on 12 new practice questions. The final 8 were kept back and run once, on V7. Nothing was changed because of them.

## How it works

1. **Is the data there?** Known gaps, such as costs, are refused in code. A model check looks for other gaps.
2. **Write SQL.** The model gets the tables and the business rules.
3. **Check it before running.** One read-only `SELECT`, real tables and values, no missing joins, no repeated rows, no open-ended dates.
4. **Check the result.** Empty answers and impossible totals are rejected.
5. **Repair or refuse.** The model gets the exact reason and up to three tries. After that, it gives no answer.

Every step is saved in a local log.

## Use it from an AI app (MCP)

`stage4_server.py` is an MCP server with two tools. The AI app writes the SQL, and the same guardrails apply.

| It answers | It refuses |
|---|---|
| ![Claude answering through the server](images/claude-answer.png) | ![Claude refusing to invent profit](images/claude-refusal.png) |

To connect Claude Desktop, run `python stage4_try.py --config` and add the printed text to its config file.

## Run it

Needs Python 3.11 or newer and [Ollama](https://ollama.com). Commands are for Windows.

```
ollama pull llama3.1:8b
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python build_warehouse.py
```

| What | Command |
|---|---|
| Question screen | `.venv\Scripts\python -m streamlit run app.py` |
| 52 code tests, no model needed | `.venv\Scripts\python -m pytest -q` |
| Try to break it, no model needed | `.venv\Scripts\python stage2_ask.py --attack` |
| Try the MCP server, no model needed | `.venv\Scripts\python stage4_try.py` |
| Accuracy on practice questions | `.venv\Scripts\python stage3_improve.py` |

## Known limits

- **One unseen question failed in one of three runs.** The model grouped by customer and returned seven part-totals instead of one number. No guardrail catches that yet.
- **The test is small.** Eight questions on three invented tables show the approach works here, not everywhere.
- **Some mistakes need an answer key.** If the SQL is valid and the number is possible, the checks can pass a wrong answer. That is why the SQL is always shown.
- **There is no login,** so it should stay on a local machine for now.
- **The log stores questions as typed.** With real data, it would need access rules and a deletion policy.
