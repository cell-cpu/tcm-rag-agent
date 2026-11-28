"""命令行调试入口：python scripts/ask.py "黄芪有什么功效？" ..."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import answer  # noqa: E402

questions = sys.argv[1:] or ["黄芪有什么功效？"]
for question in questions:
    result = answer(question)
    print(f"问：{question}")
    print(f"答：{result['answer'][:300]}")
    print(f"拒答：{result['refused']}")
    print(f"出处：{[(s['doc'], s['page'], s['score']) for s in result['sources']]}")
    for call in result["tool_calls"]:
        print(f"  · {call}")
    print("-" * 70)
