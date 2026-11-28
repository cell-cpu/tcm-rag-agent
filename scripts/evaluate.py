"""跑测试集，输出路由准确率、检索命中率、出处精确率、拒答正确率。

用法：python scripts/evaluate.py
结果写入 results/eval_report.md，便于随项目一起提交。
"""

import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 报告里有 ✅/❌，默认 GBK 控制台会因无法编码而中断
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from src.pipeline import answer  # noqa: E402

CASES = ROOT / "tests" / "eval_cases.jsonl"
REPORT = ROOT / "results" / "eval_report.md"


def parse_route(tool_calls: list[str]) -> str:
    for call in tool_calls:
        match = re.search(r"route -> \['([a-z_]+)'", call)
        if match:
            return match.group(1)
    return ""


def run_case(case: dict) -> dict:
    result = answer(case["question"])
    sources = result["sources"]
    snippets = [source["snippet"] for source in sources]
    expected = case["expect_herbs"]

    hit = True
    if expected:
        hit = all(any(herb in snippet for snippet in snippets) for herb in expected)

    precision = ""
    if expected and sources:
        good = sum(1 for snippet in snippets if any(herb in snippet for herb in expected))
        precision = f"{good / len(sources):.0%}"

    # 首位命中：期望药材是否就是第一条出处。功效反查时邻居往往也确有其效
    # （问「清热解毒、疏散风热」时连翘、薄荷都算对），精确率会低估检索质量，
    # 首位命中更能反映精排是否把正确答案顶到了最前面。
    top1 = ""
    if expected:
        top1 = bool(snippets) and any(herb in snippets[0] for herb in expected)

    return {
        "id": case["id"],
        "question": case["question"],
        "kind": case["kind"],
        "route": parse_route(result["tool_calls"]),
        "route_ok": parse_route(result["tool_calls"]) == case["expect_tool"],
        "refused": result["refused"],
        "refuse_ok": result["refused"] == case["expect_refuse"],
        "hit": hit if expected else "—",
        "top1": top1,
        "precision": precision or "—",
        "sources": len(sources),
    }


def main() -> int:
    cases = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [run_case(case) for case in cases]

    total = len(rows)
    route_ok = sum(row["route_ok"] for row in rows)
    refuse_ok = sum(row["refuse_ok"] for row in rows)
    herb_rows = [row for row in rows if row["hit"] != "—"]
    hit_ok = sum(1 for row in herb_rows if row["hit"])
    top1_ok = sum(1 for row in herb_rows if row["top1"])
    precisions = [float(row["precision"].rstrip("%")) / 100 for row in herb_rows if row["precision"] != "—"]
    avg_precision = sum(precisions) / len(precisions) if precisions else 0.0

    lines = [
        "# 测试集运行报告",
        "",
        f"- 运行时间：{datetime.now().isoformat(timespec='seconds')}",
        f"- 用例数：{total}",
        f"- 路由准确率：{route_ok}/{total} = {route_ok / total:.0%}",
        f"- 拒答正确率：{refuse_ok}/{total} = {refuse_ok / total:.0%}",
        f"- 检索命中率（期望药材出现在返回出处中）：{hit_ok}/{len(herb_rows)}"
        f" = {hit_ok / len(herb_rows):.0%}" if herb_rows else "- 检索命中率：无对应用例",
        f"- 首位命中率（期望药材是第一条出处）：{top1_ok}/{len(herb_rows)}"
        f" = {top1_ok / len(herb_rows):.0%}" if herb_rows else "- 首位命中率：无对应用例",
        f"- 出处精确率（出处中含期望药材的比例，均值）：{avg_precision:.0%}",
        "",
        "| 用例 | 类型 | 问题 | 路由 | 路由正确 | 拒答 | 拒答正确 | 命中 | 首位 | 出处精确率 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['id']} | {row['kind']} | {row['question']} | {row['route']} | "
            f"{'✅' if row['route_ok'] else '❌'} | {'是' if row['refused'] else '否'} | "
            f"{'✅' if row['refuse_ok'] else '❌'} | {row['hit']} | "
            f"{'是' if row['top1'] is True else ('否' if row['top1'] is False else '—')} | "
            f"{row['precision']} |"
        )

    report = "\n".join(lines) + "\n"
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")

    print(report)
    failed = [row for row in rows if not (row["route_ok"] and row["refuse_ok"] and row["hit"] in (True, "—"))]
    if failed:
        print(f"未通过用例：{[row['id'] for row in failed]}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
