"""按药材名抓取条目原文，生成入库文本与来源清单。

数据源：中国医药信息查询平台（www.dayi.org.cn）
词条由国家中医药管理局名词术语成果转化与规范推广项目审核认证。

只摘录「性味归经 / 功能 / 主治」三类基础字段，不摘录用法用量、注意事项，
使知识库内容与系统「不回答剂量与配伍」的安全策略保持一致。

用法：python scripts/fetch_data.py
"""

import html as htmlmod
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = RAW / "中药材条目_中国医药信息查询平台_教学演示.txt"
SOURCES = ROOT / "data" / "SOURCES.md"

BASE = "https://www.dayi.org.cn"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0 Safari/537.36"}
PAGE_SIZE = 400

# 按功效类别排列，便于人工核对覆盖面
HERBS = [
    # 补虚
    "黄芪", "人参", "党参", "西洋参", "白术", "山药", "甘草", "大枣",
    "当归", "熟地黄", "白芍", "阿胶", "何首乌", "枸杞子", "麦冬", "石斛",
    "淫羊藿", "杜仲", "菟丝子", "鹿茸",
    # 解表
    "麻黄", "桂枝", "防风", "白芷", "薄荷", "桑叶", "菊花", "柴胡", "葛根",
    # 清热
    "金银花", "黄芩", "黄连", "连翘", "蒲公英", "板蓝根", "玄参", "牡丹皮",
    "栀子", "知母", "赤芍",
    # 祛湿
    "苍术", "厚朴", "藿香", "砂仁", "薏苡仁", "茯苓",
    # 温里（附子只有生附子／炮附子／制附子等加工品条目，性味与毒性各不相同，不合并收录）
    "干姜", "肉桂", "吴茱萸",
    # 理气与消食
    "陈皮", "枳实", "木香", "香附", "山楂",
    # 活血
    "川芎", "丹参", "红花", "桃仁", "牛膝", "郁金",
    # 化痰止咳
    "半夏", "桔梗", "川贝母",
    # 安神与平肝
    "酸枣仁", "天麻", "钩藤",
    # 收涩
    "五味子", "山茱萸",
    # 其他常用
    "三七",
]


session = requests.Session()
session.headers.update(UA)


def _clean(text: str) -> str:
    return " ".join(htmlmod.unescape(re.sub(r"<[^>]+>", " ", text)).split())


def find_entry(name: str) -> tuple[str, str] | tuple[None, None]:
    """在站内检索结果里按标题精确匹配，避免抓到别名条目。"""
    resp = session.get(f"{BASE}/search", params={"keyword": name}, timeout=20)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    for match in re.finditer(r'href="(/cmedical/\d+)[^"]*"[^>]*>(.*?)</a>', resp.text, re.S):
        if _clean(match.group(2)) == name:
            return match.group(1), BASE + match.group(1)
    return None, None


def short_field(page: str, label: str) -> str:
    pattern = (
        r'<p class="short-field-title"[^>]*>'
        + re.escape(label)
        + r"</p>.*?<span title=\"([^\"]*)\" class=\"short-field-content\""
    )
    match = re.search(pattern, page, re.S)
    return _clean(match.group(1)) if match else ""


def section(page: str, anchor: str) -> str:
    pattern = r'id="' + anchor + r'".*?<div class="field-content"[^>]*>(.*?)</div>'
    match = re.search(pattern, page, re.S)
    if not match:
        return ""
    text = _clean(match.group(1))
    # 部分词条的主治是分点展开的长段落，取编号前的引导句，保持各条目篇幅一致
    cut = re.search(r"\s\d+、", text)
    return text[: cut.start()] if cut else text


def tidy_function(text: str, name: str) -> str:
    text = text.rstrip("。")
    for prefix in ("本品具有", f"{name}具有"):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    return text[: -len("的功效")] if text.endswith("的功效") else text


def tidy_indication(text: str, name: str) -> str:
    text = text.rstrip("。")
    for prefix in (
        f"{name}主要用于治疗", f"{name}用于治疗", f"{name}主要用于", f"{name}用于",
        "本品主要用于治疗", "本品用于治疗", "本品主要用于", "本品用于",
        "主要用于治疗", "用于治疗", "主要用于", "用于", "主治",
    ):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    return text.lstrip("，。、 ")


def fetch(name: str) -> dict:
    path, url = find_entry(name)
    if not url:
        raise LookupError("站内检索没有精确同名条目")
    resp = session.get(url, timeout=20)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    page = resp.text

    entry = {
        "name": name,
        "url": url,
        "latin": short_field(page, "拉丁文名"),
        "nature": short_field(page, "性味归经"),
        "function": section(page, "func"),
        "indication": section(page, "mainAttend"),
    }
    missing = [k for k in ("nature", "function", "indication") if not entry[k]]
    if missing:
        raise LookupError(f"缺少字段：{', '.join(missing)}")
    return entry


def render(entry: dict) -> list[str]:
    """一条记录拆成「性味归经 / 功能 / 主治」三段。

    每个片段都以药材名开头，既便于按名精确命中，也让向量只承载单一字段，
    避免整条记录混在一起时语义被稀释。
    """
    name = entry["name"]
    return [
        f"{name} 性味归经：{entry['nature']}。",
        f"{name} 功能：{tidy_function(entry['function'], name)}。",
        f"{name} 主治：{tidy_indication(entry['indication'], name)}。"
        f"来源：中国医药信息查询平台 {entry['url']}。",
    ]


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    day = date.today().isoformat()

    entries, failed = [], []
    for name in HERBS:
        try:
            entry = fetch(name)
        except Exception as exc:
            failed.append((name, str(exc)))
            print(f"跳过 {name}：{exc}")
        else:
            entries.append(entry)
            print(f"取到 {name}：功能 {entry['function'][:14]}…")
        time.sleep(1.2)

    if not entries:
        print("没有取得任何条目，未写入文件。")
        return 1

    paragraphs = [piece for entry in entries for piece in render(entry)]
    too_long = [piece[:12] for piece in paragraphs if len(piece) > PAGE_SIZE]
    if too_long:
        print(f"以下片段超过 {PAGE_SIZE} 字，会被再次切分：{too_long}")

    OUT.write_text("\n\n".join(paragraphs) + "\n", encoding="utf-8")

    rows = [
        "# 资料来源与使用说明",
        "",
        f"- 数据源：中国医药信息查询平台 <https://www.dayi.org.cn>",
        "- 词条审核认证：国家中医药管理局名词术语成果转化与规范推广项目",
        f"- 摘录日期：{day}",
        "- 摘录字段：性味归经、功能、主治（不含用法用量、注意事项、配伍禁忌）",
        "- 原文处理：仅去除「本品具有……的功效」等固定套语；主治为分点长段落的取编号前的引导句，"
        "未改写或增补任何表述",
        "- 用途与范围：仅供本课程作业的知识库构建与问答演示，不作临床用药依据；"
        "内容版权归原平台及词条审核机构所有，如需转载或商用请自行联系原作者。",
        "- 生成方式：`python scripts/fetch_data.py` 按条目逐条抓取，未人工改写原文。",
        "- 未收录说明：附子在原平台只有「生附子／炮附子／制附子」等加工品条目，"
        "性味与毒性各不相同，不合并成一条，避免把不同炮制品的功效混为一谈。",
        "",
        "| 药材 | 拉丁文名 | 条目地址 |",
        "| --- | --- | --- |",
    ]
    rows += [f"| {e['name']} | {e['latin'] or '—'} | {e['url']} |" for e in entries]
    if failed:
        rows += ["", "## 未收录", ""]
        rows += [f"- {name}：{reason}" for name, reason in failed]
    SOURCES.write_text("\n".join(rows) + "\n", encoding="utf-8")

    print(f"已写入 {OUT.name}（{len(entries)} 条）与 {SOURCES.name}")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
