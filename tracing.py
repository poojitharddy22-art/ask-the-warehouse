"""Ask the Warehouse, Stage 5: a log of every question and every step taken to answer it.

One line of JSON per question, in traces.jsonl. The file stays on this computer (see .gitignore).
"""
import json
import uuid
from datetime import datetime
from pathlib import Path

TRACE_PATH = Path(__file__).with_name("traces.jsonl")


def save_trace(source: str, question: str, result: str, steps: list[dict], path=None) -> str:
    """source is 'app' or 'mcp'. result is 'answered', 'refused' or 'reported wrong'."""
    trace = {
        "id": uuid.uuid4().hex[:8],
        "time": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "question": question,
        "result": result,
        "seconds": round(sum(step["seconds"] for step in steps), 2),
        "steps": steps,
    }
    try:
        with open(path or TRACE_PATH, "a", encoding="utf-8") as file:
            file.write(json.dumps(trace, ensure_ascii=False) + "\n")
    except OSError:
        pass  # a full disk or locked log must not stop the user getting an answer
    return trace["id"]


def read_traces(path=None) -> list[dict]:
    """Newest first. A damaged line is skipped, not fatal."""
    path = Path(path or TRACE_PATH)
    if not path.exists():
        return []
    traces = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            traces.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return traces[::-1]
