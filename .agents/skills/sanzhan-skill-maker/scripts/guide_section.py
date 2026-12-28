# -*- coding: utf-8 -*-
"""按需读取指南：只打印命中的章节 / 大纲 / 单个战法条目（sanzhan-skill-maker）。

用法（纯标准库，任意 Python 3.10+；在项目任意目录下执行均可）：

    python guide_section.py list                              # 列出可用的文档别名
    python guide_section.py outline <doc> [--levels 3]        # 标题大纲（带行号）
    python guide_section.py show <doc> <标题锚点> [--numbers]  # 只打印这一节
    python guide_section.py find <doc> <关键词> [--text] [--max 20]
    python guide_section.py entry <skill_id>                  # 打印单个战法条目（原文）

<doc> 写别名（skills / generals / guide / unimpl / data-readme / readme / states …），
也可以直接给相对项目根的 .md 路径。<标题锚点> 按标题文本匹配：写章节号（如 4.4.1、
5.1.3、7.8、D.2）或标题里的任意片段（如 "常见错误"、"状态重施"）。

为什么要它：CUSTOM_SKILLS.md 约 2800 行 / 159 KB、项目阅读指南约 1150 行 / 229 KB、
skills.json 约 7000 行——通读会撑爆上下文。锚点按标题文本定位，文档改动了行号也不受影响。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]

# 别名 → 相对项目根的路径（Guide/ 与 battle_arena/ 下的主要文档）。
DOCS: dict[str, str] = {
    "skills": "Guide/自定义武将和战法教程/CUSTOM_SKILLS.md",
    "generals": "Guide/自定义武将和战法教程/CUSTOM_GENERALS.md",
    "guide": "Guide/项目阅读指南/项目阅读指南.md",
    "unimpl": "Guide/暂未实现部分/三战官方战法暂未实现机制.md",
    "round-phases": "Guide/对战回合与阶段说明/ROUND_PHASES.md",
    "web-ui-plan": "Guide/对战网页设计计划/WEB_UI_PLAN.md",
    "engine": "Guide/引擎说明/VENDORED_ENGINE_NOTICE.md",
    "damage": "Guide/伤害、伤兵和回复公式/伤害公式.md",
    "wounded": "Guide/伤害、伤兵和回复公式/伤兵机制.md",
    "heal": "Guide/伤害、伤兵和回复公式/治疗公式.md",
    "states": "Guide/状态说明/状态说明.md",
    "states-detail": "Guide/状态说明/各种状态详细说明.md",
    "states-stack": "Guide/状态说明/状态叠加和刷新.md",
    "states-store": "Guide/状态说明/状态存储器.md",
    "false-report": "Guide/状态说明/伪报效果简析.md",
    "states-remove-plan": "Guide/状态说明/状态移除机制整改计划.md",
    "data-readme": "battle_arena/data/README.md",
    "readme": "battle_arena/README.md",
}

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
DATA_DIR = ROOT / "battle_arena" / "data"
TESTS_DIR = ROOT / "battle_arena" / "tests"


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def step_fence(fence: tuple[str, int] | None, stripped: str) -> tuple[str, int] | None:
    """围栏状态机：开栏与闭栏按字符种类配对，闭栏长度不短于开栏
    （这样四个反引号的围栏里可以放三个反引号的嵌套示例）。"""
    matched = FENCE_RE.match(stripped)
    if not matched:
        return fence
    marker, rest = matched.group(1), matched.group(2).strip()
    if fence is None:
        return marker[0], len(marker)
    char, length = fence
    if marker[0] == char and len(marker) >= length and not rest:
        return None
    return fence


def resolve_doc(name: str) -> Path:
    if name in DOCS:
        return ROOT / DOCS[name]
    candidate = Path(name)
    if candidate.suffix.lower() == ".md":
        return candidate if candidate.is_absolute() else ROOT / candidate
    lowered = name.lower()
    hits = [
        alias
        for alias, rel in DOCS.items()
        if alias.startswith(lowered) or Path(rel).stem.lower() == lowered
    ]
    hits = sorted(set(hits))
    if len(hits) == 1:
        return ROOT / DOCS[hits[0]]
    raise SystemExit(
        f"无法确定文档 {name!r}（候选：{hits or '无'}）。用 `list` 查看全部别名。"
    )


def scan_headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """返回 (行下标, 级别, 标题文本)，跳过代码围栏里的 # 行。"""
    headings: list[tuple[int, int, str]] = []
    fence: tuple[str, int] | None = None
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if FENCE_RE.match(stripped):
            fence = step_fence(fence, stripped)
            continue
        if fence is not None:
            continue
        matched = HEADING_RE.match(line)
        if matched:
            headings.append((index, len(matched.group(1)), matched.group(2)))
    return headings


def match_heading(
    headings: list[tuple[int, int, str]], anchor: str
) -> tuple[int, list[tuple[int, int, str]]]:
    """按锚点找标题。返回 (命中下标 或 -1, 候选列表)。"""
    needle = anchor.strip()
    numbered = re.compile(r"^" + re.escape(needle) + r"(?![\d.])")
    exact = [item for item in headings if numbered.match(item[2])]
    if len(exact) == 1:
        return headings.index(exact[0]), exact
    fuzzy = exact if exact else [item for item in headings if needle in item[2]]
    if len(fuzzy) == 1:
        return headings.index(fuzzy[0]), fuzzy
    return -1, fuzzy


def section(lines: list[str], headings: list[tuple[int, int, str]], index: int) -> list[str]:
    """从标题行到下一个同级或更高级标题之前。"""
    start, level, _ = headings[index]
    end = len(lines)
    for position, candidate_level, _ in headings:
        if position > start and candidate_level <= level:
            end = position
            break
    return lines[start:end]


def read_section(doc_path: Path, anchor: str) -> str | None:
    """读取 doc_path 中锚点命中的章节原文（供 AI 导入的提示词路由复用）。

    锚点定位规则与 CLI 的 ``show`` 完全一致（标题文本匹配，唯一命中才算数）；
    打不到唯一标题或文件不可读时返回 None，不抛错。
    """

    try:
        lines = read_lines(doc_path)
    except OSError:
        return None
    headings = scan_headings(lines)
    index, _candidates = match_heading(headings, anchor)
    if index < 0:
        return None
    return "\n".join(section(lines, headings, index))


def cmd_outline(args: argparse.Namespace) -> int:
    path = resolve_doc(args.doc)
    lines = read_lines(path)
    headings = scan_headings(lines)
    print(f"# {path.relative_to(ROOT).as_posix()}  ({len(lines)} 行)")
    for index, level, text in headings:
        if level <= args.levels:
            print(f"L{index + 1:<5} {'#' * level} {text}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    path = resolve_doc(args.doc)
    lines = read_lines(path)
    headings = scan_headings(lines)
    index, candidates = match_heading(headings, args.anchor)
    if index < 0:
        print(f"未找到唯一标题 {args.anchor!r}（{path.name}）。候选：")
        for position, level, text in candidates[:30]:
            print(f"  L{position + 1:<5} {'#' * level} {text}")
        if not candidates:
            print("  （无）——可用 `outline` 查看大纲，或 `find --text` 搜正文")
        return 2
    body = section(lines, headings, index)
    start_line = headings[index][0]
    print(f"# {path.relative_to(ROOT).as_posix()}  L{start_line + 1}-L{start_line + len(body)}")
    for offset, line in enumerate(body):
        if args.numbers:
            print(f"L{start_line + offset + 1:<5}| {line}")
        else:
            print(line)
    print()
    print(f"# （共 {len(body)} 行；来源 {path.name} L{start_line + 1}）")
    return 0


def cmd_find(args: argparse.Namespace) -> int:
    path = resolve_doc(args.doc)
    lines = read_lines(path)
    keyword = args.keyword
    lowered = keyword.lower()
    hits = 0
    if not args.text:
        for index, level, text in scan_headings(lines):
            if lowered in text.lower():
                print(f"L{index + 1:<5} {'#' * level} {text}")
                hits += 1
                if hits >= args.max:
                    break
        if hits:
            return 0
    fence: tuple[str, int] | None = None
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        if FENCE_RE.match(stripped):
            fence = step_fence(fence, stripped)
            continue
        if fence is not None:
            continue
        if lowered in line.lower():
            print(f"L{index + 1:<5} {line.strip()[:200]}")
            hits += 1
            if hits >= args.max:
                break
    if not hits:
        print(f"未找到 {keyword!r}（{path.name}）")
    return 0 if hits else 2


def _entry_span(lines: list[str], key: str) -> tuple[int, int] | None:
    """定位 `"key": {` 并用括号计数找到配对的 `}`，返回 1-based 起止行。"""
    opener = re.compile(r'^\s*"' + re.escape(key) + r'"\s*:\s*\{')
    start: int | None = None
    depth = 0
    in_string = False
    escaped = False
    for index, line in enumerate(lines):
        if start is None:
            if opener.match(line):
                start = index
            else:
                continue
        for char in line:
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return start + 1, index + 1
    return None


def _print_entry(path: Path, key: str) -> bool:
    lines = read_lines(path)
    span = _entry_span(lines, key)
    if span is None:
        return False
    first, last = span
    print(f"## {path.relative_to(ROOT).as_posix()}  L{first}-L{last}")
    for number in range(first, last + 1):
        print(lines[number - 1])
    print()
    return True


def cmd_entry(args: argparse.Namespace) -> int:
    skill_id = args.skill_id
    found = False
    for name in ("skills.json", "test_skills.json"):
        path = DATA_DIR / name
        if not path.exists():
            continue
        found = _print_entry(path, skill_id) or found
    if not found:
        print(f"未找到战法 {skill_id!r}（已查 skills.json / test_skills.json）")
        return 2
    config_path = DATA_DIR / "skill_config.json"
    if config_path.exists():
        _print_entry(config_path, skill_id)
    references = []
    if TESTS_DIR.is_dir():
        for test_file in sorted(TESTS_DIR.glob("test_*.py")):
            text = test_file.read_text(encoding="utf-8", errors="replace")
            if f'"{skill_id}"' in text or f"'{skill_id}'" in text:
                references.append(test_file.name)
    print(f"## 引用该战法的测试文件：{', '.join(references) or '（无）'}")
    return 0


def cmd_list(_: argparse.Namespace) -> int:
    for alias, rel in DOCS.items():
        print(f"{alias:20} {rel}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="按需读取项目指南 / 战法条目（只打印命中的部分）"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    list_parser = sub.add_parser("list", help="列出文档别名")
    list_parser.set_defaults(func=cmd_list)

    outline_parser = sub.add_parser("outline", help="打印标题大纲")
    outline_parser.add_argument("doc")
    outline_parser.add_argument("--levels", type=int, default=6, help="最多显示到几级标题")
    outline_parser.set_defaults(func=cmd_outline)

    show_parser = sub.add_parser("show", help="只打印某一节")
    show_parser.add_argument("doc")
    show_parser.add_argument("anchor", help="章节号或标题片段")
    show_parser.add_argument("--numbers", action="store_true", help="带行号输出")
    show_parser.set_defaults(func=cmd_show)

    find_parser = sub.add_parser("find", help="在标题（或正文）里搜关键词")
    find_parser.add_argument("doc")
    find_parser.add_argument("keyword")
    find_parser.add_argument("--text", action="store_true", help="搜正文而不只是标题")
    find_parser.add_argument("--max", type=int, default=20, help="最多显示条数")
    find_parser.set_defaults(func=cmd_find)

    entry_parser = sub.add_parser("entry", help="打印单个战法条目原文")
    entry_parser.add_argument("skill_id")
    entry_parser.set_defaults(func=cmd_entry)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
