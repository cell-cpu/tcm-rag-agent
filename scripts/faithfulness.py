"""用大模型当判分员，检查回答是否都能在检索证据里找到依据（faithfulness）。

用法：python scripts/faithfulness.py
结果写入 results/faithfulness_report.md。

指标口径参照 RAGAS 的 faithfulness：把回答拆成事实性结论，逐条核对是否被
给定片段支持。这里是模型判定而非人工标注，报告里如实写明，并保留原始判定
理由，便于人工抽查复核。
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

from src.config import get_settings  # noqa: E402
from src.llm import chat  # noqa: E402
from src.pipeline import answer  # noqa: E402

CASES = ROOT / "tests" / "eval_cases.jsonl"
REPORT = ROOT / "results" / "faithfulness_report.md"
JUDGE_TEMPERATURE = 0.0

JUDGE_PROMPT = """你是严格的审稿人。下面给出【问题】【资料片段】【回答】。
请只依据【资料片段】核对【回答】中的每一条事实性结论：
- 能由片段直接支持，算有依据；
- 片段里没有、或补充了片段之外的常识，算无依据；
- 回答里出现「资料中未找到」「无法回答」这类说明，不算编造，视为有依据。

只输出一个 JSON 对象，不要任何解释：
{"verdict": "all" 或 "partial" 或 "none", "unsupported": ["无依据的结论，最多三条"]}
verdict 取值含义：all = 全部有依据；partial = 部分有依据；none = 基本没有依据。"""


def judge(settings, question: str, evidence: str, answer_text: str) -> dict:
    messages = [
        {"role": "system", "content": JUDGE_PROMPT},
        {"role": "user", "content": f"【问题】\n{question}\n\n【资料片段】\n{evidence}\n\n【回答】\n{answer_text}"},
    ]
    raw = chat(settings, messages, temperature=JUDGE_TEMPERATURE)
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise ValueError(f"判分结果不是 JSON：{raw[:120]}")
    data = json.loads(match.group(0))
    verdict = str(data.get("verdict", "")).lower()
    if verdict not in ("all", "partial", "none"):
        raise ValueError(f"未知的 verdict：{verdict}")
    return {"verdict": verdict, "unsupported": [str(x) for x in data.get("unsupported") or []]}


def main() -> int:
    settings = get_settings()
    if not settings.llm_api_key:
        print("未配置 LLM_API_KEY，跳过 faithfulness 评测（该指标需要模型作答与判分）。")
        return 0

    cases = [
        json.loads(line)
        for line in CASES.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    cases = [
        case for case in cases
        if case["kind"] in ("answerable", "semantic", "compare") and not case["expect_refuse"]
    ]

    rows, judged, skipped = [], 0, 0
    evidences: dict[str, str] = {}
    for case in cases:
        result = answer(case["question"])
        answer_text = result["answer"]
        sources = result["sources"]
        if result["refused"] or not sources or "当前只展示检索结果" in answer_text:
            skipped += 1
            rows.append({"id": case["id"], "question": case["question"], "verdict": "skip", "unsupported": []})
            continue

        evidence = "\n\n".join(
            f"[{source['index']}] {source['text']}" for source in sources
        )
        evidences[case["id"]] = evidence
        try:
            verdict = judge(settings, case["question"], evidence, answer_text)
        except Exception as exc:
            skipped += 1
            rows.append(
                {
                    "id": case["id"],
                    "question": case["question"],
                    "verdict": "error",
                    "unsupported": [f"判分失败：{exc}"],
                }
            )
            continue

        judged += 1
        rows.append({"id": case["id"], "question": case["question"], **verdict})

    faithful = sum(1 for row in rows if row["verdict"] == "all")
    rate = faithful / judged if judged else 0.0

    # 反向对照：判分员如果无差别给 all，这个指标就没有意义，所以固定放一条
    # 编造的回答进去，要求它必须被识别出来。
    control = None
    control_evidence = evidences.get("q01") or next(iter(evidences.values()), "")
    if control_evidence:
        fabricated = "黄芪能显著降低血糖，临床上用于治疗糖尿病，每日用量30克，还可抑制肿瘤生长。"
        try:
            control = judge(settings, "黄芪有什么功效？", control_evidence, fabricated)
        except Exception as exc:
            control = {"verdict": "error", "unsupported": [str(exc)]}
    control_caught = bool(control) and control["verdict"] in ("partial", "none")

    lines = [
        "# Faithfulness 评测报告",
        "",
        f"- 运行时间：{datetime.now().isoformat(timespec='seconds')}",
        f"- 判定模型：{settings.llm_model}（同一模型作答与判分，未做人工标注）",
        f"- 参与判分的用例：{judged}（跳过 {skipped} 条：拒答、无出处或模型不可用）",
        f"- 全部有依据（all）：{faithful}/{judged} = {rate:.0%}",
        "",
        "> 口径：参照 RAGAS 的 faithfulness，把回答里的事实性结论逐条对照给定片段。",
        "> 这是模型判定，不是人工标注，存在系统性偏差；结论应结合人工抽查解读。",
        "",
        "## 反向对照",
        "",
        f"- 故意编造的回答被判定为 `{control['verdict'] if control else '未运行'}`"
        f"（{'✅ 判分员能识别编造内容' if control_caught else '❌ 判分员未识别，本次 100% 不可信'}）",
        f"- 提出的无依据结论：{'；'.join(control['unsupported']) if control and control['unsupported'] else '无'}",
        "",
        "| 用例 | 问题 | 判定 | 无依据的结论 |",
        "| --- | --- | --- | --- |",
    ]
    for row in rows:
        marks = {"all": "✅ 全部有依据", "partial": "⚠️ 部分有依据", "none": "❌ 基本无依据",
                 "skip": "— 跳过", "error": "— 判分失败"}
        unsupported = "；".join(row["unsupported"]) if row["unsupported"] else ""
        lines.append(
            f"| {row['id']} | {row['question']} | {marks.get(row['verdict'], row['verdict'])} | {unsupported} |"
        )

    report = "\n".join(lines) + "\n"
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")
    print(report)
    # 反向对照没通过，说明判分员不可信，如实以非零退出
    return 0 if (control is None or control_caught) else 1


if __name__ == "__main__":
    sys.exit(main())
