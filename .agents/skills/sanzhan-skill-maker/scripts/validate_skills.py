# -*- coding: utf-8 -*-
"""战法库校验 + 文档计数核对（sanzhan-skill-maker）。

用法（在项目任意目录下执行；脚本会自动改用 battle_arena/.venv 的解释器）：

    python validate_skills.py                       # 全库校验（数据 + config）
    python validate_skills.py --counts              # 另核对文档里的战法数 / 用例数
    python validate_skills.py --list keys|trigger-keys|events|targets|actions|state-names

退出码：0 全部通过；1 有问题。

检查项：
  1. JSON 可解析且无重复键（json.loads 遇重复键静默取后者，重复的战法 ID 会被覆盖）
  2. 两个库的每个条目都能过 parse_skill_spec——触发器 / 伤害 / 条件里的未知键在这一步报错
  3. 条目顶层未知键——parse_skill_spec 只取已知字段，顶层写错键名不会有任何提示，
     这里按已知键清单兜底（改了 parse_skill_spec 就同步 KNOWN_TOP_KEYS）
  4. 主库 skills.json 禁止出现 description / source / sources / source_title / library_group
     （v4.65 起元数据只在 skill_config.json；tests/test_data_files.py 也会查）
  5. skill_config.json 覆盖全部战法 ID，description 非空，tags 恰好 8 个键且每个都是
     不重复的字符串数组
  6. conditional 的分支重复写法（v5.16）：同一 conditional 里两个分支各自带 actions，
     动作类型序列相同、或一方只比另一方多出末尾的动作——分支只差参数，应改成
     顶层 actions 模板 + overrides
  7. 拓印库（v5.18）：tuo_skills.json 存在且非空时，条目照主库规则校验
     （顶层键 / 元数据位置 / parse），tuo_skill_config.json 覆盖检查同规则；
     空库 / 缺失跳过，--counts 计数不含拓印库
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ARENA = ROOT / "battle_arena"
DATA = ARENA / "data"
TESTS = ARENA / "tests"

# parse_skill_spec 及其直接效果解析器读取的条目顶层键（config.py:5396 起）。
# notes / influence_notes 不参与解析，只是给人看的口径记录。
# 动作内部键不进本清单（条目顶层写它们应报未知键）；它们由
# parse_entry_problems 走真实解析器校验，如 v5.41 的
# conditional.target_count（动作内）与 recovery.split_among_targets。
KNOWN_TOP_KEYS: set[str] = {
    "id", "name", "type", "level",
    "target", "target_count",
    "damage", "damages", "apply_states", "recovery", "effects",
    "dispel", "cleanse",
    "scaling",
    "activation_chance", "activation_chance_bonus",
    "preparation", "prepare_effects", "prepare_hasten", "cooldown_rounds",
    "removable_roll",
    "required_troop_type", "special_troop_id", "applicable_troop_types",
    "triggers", "actions",
    "notes", "influence_notes",
}
# 测试库条目仍允许带旧式元数据（回退用）。
TEST_ONLY_KEYS = {"description", "source", "sources", "source_title", "library_group"}
META_KEYS = {"description", "source", "sources", "source_title", "library_group"}
TAG_KEYS = {
    "effect", "damage_type", "damage_state", "target", "scope",
    "control", "buff", "debuff",
}
# action_executor._execute_one 支持的动作类型（config._parse_action 解析）。
# 动作内部键（v5.41：conditional 的 target_count、recovery 的
# split_among_targets 等）由 parse_entry_problems 走真实解析器校验。
ACTION_TYPES = (
    "damage", "state", "recovery", "heal_by_damage", "stack_layer_damage",
    "settle_dot", "remove_state", "distribute_state", "redirect_normal_attack",
    "redirect_skill_targets",
    "attribute", "steal", "transfer", "group", "repeat", "repeat_per_dot_type",
    "conditional", "advantage_state", "dispel", "cleanse", "copy_state",
    "normal_attack", "cancel_active_skill", "force_cast", "duel",
)

_problems: list[str] = []


def problem(message: str) -> None:
    _problems.append(message)
    print(f"[问题] {message}")


def use_venv() -> None:
    """裸 `python` 在这台机器上是存根；统一改用项目虚拟环境里的解释器。"""
    candidates = [
        ARENA / ".venv" / "Scripts" / "python.exe",
        ARENA / ".venv" / "bin" / "python",
    ]
    venv_python = next((item for item in candidates if item.exists()), None)
    if venv_python is None:
        return
    try:
        same = Path(sys.executable).resolve() == venv_python.resolve()
    except OSError:
        same = False
    if same:
        return
    sys.exit(
        subprocess.call([str(venv_python), "-X", "utf8", __file__, *sys.argv[1:]])
    )


def load_json(path: Path) -> object:
    duplicates: list[str] = []

    def hook(pairs: list[tuple[str, object]]) -> dict:
        out: dict = {}
        for key, value in pairs:
            if key in out:
                duplicates.append(key)
            out[key] = value
        return out

    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=hook)
    except json.JSONDecodeError as error:
        problem(f"{path.name} 不是合法 JSON：{error}")
        return {}
    for key in sorted(set(duplicates)):
        problem(f"{path.name} 存在重复键 {key!r}（后者覆盖前者）")
    return data


def library_of(doc: object) -> dict:
    if not isinstance(doc, dict):
        return {}
    library = doc.get("skill_library")
    return library if isinstance(library, dict) else {}


def entry_problems(
    label: str, skill_id: str, entry: object, allowed: set[str], *,
    forbid_meta: bool,
) -> list[str]:
    """单条目的结构问题（纯函数：不打印、不写全局，供 AI 导入复用）。

    消息文案与 CLI 全库校验完全一致；返回空列表 = 通过。
    """

    if not isinstance(entry, dict):
        return [f"{label}.{skill_id} 不是 JSON 对象"]
    problems: list[str] = []
    unknown = sorted(set(entry) - allowed)
    if unknown:
        problems.append(
            f"{label}.{skill_id} 顶层有未知键 {unknown}——解析器会静默忽略，"
            "写错键名不会有任何报错"
        )
    if forbid_meta:
        meta = sorted(set(entry) & META_KEYS)
        if meta:
            problems.append(
                f"{label}.{skill_id} 含元数据键 {meta}——主库只放战斗字段，"
                "介绍 / 来源 / 分类写到 skill_config.json"
            )
    problems.extend(branch_duplicate_problems(label, skill_id, entry))
    return problems


def check_entries(
    label: str, library: dict, allowed: set[str], *, forbid_meta: bool
) -> None:
    for skill_id, entry in library.items():
        for message in entry_problems(
            label, skill_id, entry, allowed, forbid_meta=forbid_meta
        ):
            problem(message)


def _own_action_types(branch: object) -> list[str] | None:
    """分支自带 actions 时返回动作类型序列（缺 type 记成空串），否则 None。"""
    if not isinstance(branch, dict) or not isinstance(branch.get("actions"), list):
        return None
    return [
        action.get("type", "") if isinstance(action, dict) else ""
        for action in branch["actions"]
    ]


def branch_duplicate_problems(label: str, skill_id: str, entry: dict) -> list[str]:
    """分支只差参数 → 一律「顶层 actions 模板 + overrides」（用户规定，v5.16）。

    纯函数版：每个 conditional 最多一条问题，列出涉及的分支序号。
    """

    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            branches = node.get("branches")
            if node.get("type") == "conditional" and isinstance(branches, list):
                own = [
                    (index, types)
                    for index, branch in enumerate(branches)
                    if (types := _own_action_types(branch)) is not None
                ]
                flagged: set[int] = set()
                for (first, a), (second, b) in itertools.combinations(own, 2):
                    shorter, longer = sorted((a, b), key=len)
                    if shorter == longer[: len(shorter)]:
                        flagged.update((first, second))
                if flagged:
                    positions = "、".join(
                        str(index + 1) for index in sorted(flagged)
                    )
                    found.append(
                        f"{label}.{skill_id}：conditional 的第 {positions} 个分支"
                        "各自带 actions，动作类型序列相同或只差末尾的动作——"
                        "分支只差参数，应改成顶层 actions 模板 + overrides"
                        "（嵌套参数用 \"1.follow_up[1]\" 寻址，不要的动作 / 键用 "
                        "null 删除）"
                    )
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(entry.get("actions"))
    walk(entry.get("triggers"))
    return found


def check_branch_duplicates(label: str, skill_id: str, entry: dict) -> None:
    for message in branch_duplicate_problems(label, skill_id, entry):
        problem(message)


def parse_entry_problems(skill_id: str, entry: object) -> list[str]:
    """对单个战法条目跑 parse_skill_spec（纯函数，供 AI 导入复用）。

    entry 是不含 id 的库内条目（与 skills.json 的值同形）；调用方负责
    保证 battle_arena 可导入（sys.path 含项目 battle_arena 目录）。
    """

    sys.path.insert(0, str(ARENA))
    try:
        from battle_arena.config import ConfigError, parse_skill_spec
    except Exception as error:  # noqa: BLE001 - 环境问题要原样呈现
        return [f"无法导入 battle_arena.config：{error!r}"]
    try:
        parse_skill_spec(skill_id, f"$.skill_library.{skill_id}",
                         {skill_id: entry})
    except ConfigError as error:
        return [f"{skill_id} 解析失败：{error}"]
    except Exception as error:  # noqa: BLE001
        return [f"{skill_id} 解析时抛出 {type(error).__name__}：{error}"]
    return []


def check_parse(merged: dict) -> None:
    for skill_id in merged:
        for message in parse_entry_problems(skill_id, merged[skill_id]):
            problem(message)


def config_entry_problems(
    item: object, skill_id: str, *, label: str = "skill_config.json"
) -> list[str]:
    """单个 skill_config 条目的问题（纯函数，供 AI 导入复用）。

    只查条目本身（description / tags），不查覆盖关系；文案与 CLI 一致。
    """

    if not isinstance(item, dict):
        return [f"{label}.{skill_id} 不是 JSON 对象"]
    problems: list[str] = []
    if not str(item.get("description") or "").strip():
        problems.append(f"{label}.{skill_id} 缺少 description")
    tags = item.get("tags")
    if not isinstance(tags, dict):
        problems.append(f"{label}.{skill_id} 缺少 tags")
        return problems
    missing, extra = TAG_KEYS - set(tags), set(tags) - TAG_KEYS
    if missing or extra:
        problems.append(
            f"{label}.{skill_id}.tags 键不符：缺 {sorted(missing)} 多 {sorted(extra)}"
        )
    for key in sorted(TAG_KEYS & set(tags)):
        values = tags[key]
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip() for value in values
        ):
            problems.append(f"{label}.{skill_id}.tags.{key} 必须是字符串数组")
        elif len(values) != len(set(values)):
            problems.append(f"{label}.{skill_id}.tags.{key} 有重复值")
    return problems


def check_skill_config(
    configs: dict, all_ids: set[str], *, label: str = "skill_config.json"
) -> None:
    config_ids = set(configs)
    for skill_id in sorted(all_ids - config_ids):
        problem(f"{label} 缺少 {skill_id} 的介绍 / 标签条目")
    for skill_id in sorted(config_ids - all_ids):
        problem(f"{label} 多出 {skill_id}（两个战法库里都没有）")
    for skill_id in sorted(all_ids & config_ids):
        for message in config_entry_problems(
            configs[skill_id], skill_id, label=label
        ):
            problem(message)


def count_test_cases() -> tuple[int, int]:
    """返回 (测试文件数, 用例数)。用例数用 unittest 的加载器统计（只导入、不执行），
    与 `python -m unittest discover -s tests` 打印的 `Ran N tests` 一致；
    按 `def test_` 正则数会把非用例的辅助函数也算进去。"""
    files = sorted(TESTS.glob("test_*.py"))
    import unittest

    sys.path.insert(0, str(ARENA))
    saved_path = sys.path[:]
    saved_modules = set(sys.modules)
    try:
        suite = unittest.defaultTestLoader.discover(
            str(TESTS), pattern="test_*.py", top_level_dir=str(TESTS)
        )
        return len(files), suite.countTestCases()
    except Exception as error:  # noqa: BLE001 - 回退到正则并说明
        print(f"[提示] unittest 加载失败（{error!r}），改用正则统计，可能多算")
        pattern = re.compile(r"^\s+def test_\w+\(", re.MULTILINE)
        return len(files), sum(
            len(pattern.findall(path.read_text(encoding="utf-8", errors="replace")))
            for path in files
        )
    finally:
        # 不让测试模块的导入污染后续的 config 导入。
        for name in set(sys.modules) - saved_modules:
            if name.startswith("test_"):
                del sys.modules[name]
        sys.path[:] = saved_path


def actual_counts() -> dict[str, int]:
    main = library_of(load_json(DATA / "skills.json"))
    test = library_of(load_json(DATA / "test_skills.json"))
    raw = load_json(DATA / "skills.json")
    special = raw.get("special_states") if isinstance(raw, dict) else None
    configs_doc = load_json(DATA / "skill_config.json")
    configs = (
        configs_doc.get("skills") if isinstance(configs_doc, dict) else None
    )
    files, cases = count_test_cases()
    return {
        "main": len(main),
        "test": len(test),
        "config": len(configs) if isinstance(configs, dict) else 0,
        "special": len(special) if isinstance(special, dict) else 0,
        "files": files,
        "cases": cases,
    }


def expect_count(path: Path, label: str, pattern: str, actual: int) -> None:
    """在文档里找 pattern（含一个数字捕获组），与 actual 比较。"""
    text = path.read_text(encoding="utf-8")
    matched = re.search(pattern, text)
    if matched is None:
        problem(f"{path.name}：没找到「{label}」的原句——文档措辞变了，请更新本脚本的 --counts 规则")
        return
    line = text.count("\n", 0, matched.start()) + 1
    found = int(matched.group(1))
    if found == actual:
        print(f"[OK]   {path.name}:{line} {label} = {actual}")
    else:
        problem(f"{path.name}:{line} {label} 写的是 {found}，实际 {actual}")


def check_counts(counts: dict[str, int]) -> None:
    data_readme = DATA / "README.md"
    readme = ARENA / "README.md"
    guide = ROOT / "Guide" / "项目阅读指南" / "项目阅读指南.md"
    main, test, cases, files = (
        counts["main"], counts["test"], counts["cases"], counts["files"]
    )
    print(f"实际：三战 {main} / 测试 {test} / config {counts['config']} / "
          f"special_states {counts['special']} / 测试文件 {files} / 用例 {cases}")
    expect_count(data_readme, "三战战法数（表格行）", r"【三战】战法库（(\d+) 个", main)
    expect_count(data_readme, "测试战法数（表格行）", r"【测试】战法库：[^（\n]*（(\d+) 个", test)
    expect_count(data_readme, "当前规模行", r"自定义战法：三战 (\d+) 个 \+ 测试 \d+ 个", main)
    expect_count(data_readme, "当前规模行（测试）", r"自定义战法：三战 \d+ 个 \+ 测试 (\d+) 个", test)
    expect_count(data_readme, "覆盖全部", r"覆盖全部 (\d+) 个战法", main + test)
    expect_count(readme, "数据规模行（三战）", r"\*\*三战\*\* \d+ 武将 / (\d+) 战法", main)
    expect_count(readme, "数据规模行（测试）", r"\*\*测试\*\* \d+ 武将 / (\d+) 战法", test)
    expect_count(readme, "目录树 test_skills", r"test_skills\.json[^\n]*?(\d+) 个）", test)
    expect_count(readme, "用例数", r"(\d+) 个用例覆盖", cases)
    expect_count(guide, "§6 三战战法数", r"【三战】(\d+) 个战法", main)
    expect_count(guide, "§6 测试战法数", r"【测试】(\d+) 个战法", test)
    expect_count(guide, "§1 精简树 test_skills", r"test_skills\.json[^\n]*?(\d+) 个；", test)
    expect_count(guide, "代码规模表 测试文件数", r"battle_arena/tests/` \| (\d+) 个 `\.py`", files)
    expect_count(guide, "代码规模表 用例数", r"battle_arena/tests/` \| \d+ 个 `\.py` \| unittest 用例（实测 (\d+) 个）", cases)
    expect_count(guide, "§9 标题 文件数", r"## 9\. tests/ 测试（(\d+) 个文件", files)
    expect_count(guide, "§9 标题 用例数", r"## 9\. tests/ 测试（\d+ 个文件，实测 (\d+) 个用例）", cases)
    expect_count(guide, "§9 实测注", r"Ran (\d+) tests", cases)


def print_listing(name: str) -> None:
    sys.path.insert(0, str(ARENA))
    if name == "keys":
        print("\n".join(sorted(KNOWN_TOP_KEYS)))
    elif name == "actions":
        print("\n".join(ACTION_TYPES))
    elif name == "state-names":
        from battle_arena.report import _STATE_NAMES

        for state_id, display in _STATE_NAMES.items():
            print(f"{state_id:36} {display}")
    elif name in ("trigger-keys", "events", "targets"):
        from battle_arena import config, targeting

        if name == "trigger-keys":
            print("\n".join(sorted(config._TRIGGER_LEVEL_KEYS)))
        elif name == "events":
            for event in config._TRIGGER_EVENTS:
                suffix = "  （战法发动类：event 可写成数组）" if event in config._SKILL_CAST_EVENTS else ""
                print(event + suffix)
        else:
            for target in config.LEGACY_TARGET_MODE_NAMES:
                print(target)
            for alias in sorted(targeting.ARENA_TARGET_MODE_NAMES):
                if alias not in config.LEGACY_TARGET_MODE_NAMES:
                    print(alias)
    else:
        raise SystemExit(f"未知列表 {name!r}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="战法库校验 + 文档计数核对")
    parser.add_argument("--counts", action="store_true", help="另核对文档里的计数")
    parser.add_argument("--list", dest="listing", choices=[
        "keys", "trigger-keys", "events", "targets", "actions", "state-names",
    ], help="打印权威清单后退出")
    args = parser.parse_args(argv)
    if args.listing:
        print_listing(args.listing)
        return 0
    use_venv()
    os.chdir(ARENA)

    main_doc = load_json(DATA / "skills.json")
    test_doc = load_json(DATA / "test_skills.json")
    config_doc = load_json(DATA / "skill_config.json")
    main_lib, test_lib = library_of(main_doc), library_of(test_doc)
    for skill_id in sorted(set(main_lib) & set(test_lib)):
        problem(f"{skill_id} 同时出现在两个库里（测试库会覆盖主库）")
    check_entries("skills.json", main_lib, KNOWN_TOP_KEYS, forbid_meta=True)
    check_entries("test_skills.json", test_lib, KNOWN_TOP_KEYS | TEST_ONLY_KEYS,
                  forbid_meta=False)
    merged = {**main_lib, **test_lib}
    # 拓印库（v5.18）：存在且非空才校验（空库 / 缺失跳过；--counts 不计拓印）。
    tuo_lib = {}
    tuo_path = DATA / "tuo_skills.json"
    if tuo_path.exists():
        tuo_lib = library_of(load_json(tuo_path))
        if tuo_lib:
            for skill_id in sorted(set(tuo_lib) & set(merged)):
                problem(f"{skill_id} 同时出现在拓印库（tuo_ 前缀不应撞库）")
            check_entries("tuo_skills.json", tuo_lib, KNOWN_TOP_KEYS,
                          forbid_meta=True)
            merged = {**merged, **tuo_lib}
            tuo_config_doc = load_json(DATA / "tuo_skill_config.json")
            tuo_configs = (
                tuo_config_doc.get("skills")
                if isinstance(tuo_config_doc, dict) else None
            )
            check_skill_config(
                tuo_configs if isinstance(tuo_configs, dict) else {},
                set(tuo_lib), label="tuo_skill_config.json",
            )
    check_parse(merged)
    # 主库覆盖检查不含拓印 id：tuo_* 的介绍/标签在 tuo_skill_config.json
    # 校验（上方），主 skill_config.json 永远不会有这些条目。
    configs = config_doc.get("skills") if isinstance(config_doc, dict) else None
    check_skill_config(
        configs if isinstance(configs, dict) else {}, set(merged) - set(tuo_lib)
    )

    if args.counts:
        check_counts(actual_counts())

    total = len(main_lib), len(test_lib)
    if _problems:
        print(f"\n共 {len(_problems)} 个问题（三战 {total[0]} / 测试 {total[1]} 个战法已全部解析）")
        return 1
    print(f"\n全部通过：三战 {total[0]} + 测试 {total[1]} 个战法解析正常，"
          "顶层键、元数据位置、skill_config 覆盖与标签均合规"
          + ("，文档计数一致" if args.counts else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
