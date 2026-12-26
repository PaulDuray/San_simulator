# -*- coding:utf-8 -*-
"""字段消费登记检查（v4.81）：动作数据类的每个字段必须有人读。

规则（文本级检查，抓的是"任何地方都没读"的死字段，如 v4.81 之前的
final_rate；抓不到"读了但分支进不去"）：

1. 字段名以属性读取（``.字段名``）或字符串键（``"字段名"``）出现在
   ``action_executor.py`` 里 → 通过；
2. 否则必须在 ``EXTERNAL_CONSUMERS`` 里登记消费模块，且字段名出现在
   该模块源码里 → 通过；
3. 否则必须在 ``EXEMPT`` 里登记豁免原因（经 replace() / dataclasses.fields
   批量处理等确实无法按名检索的字段）→ 通过；
4. 都不满足 → 失败。新增字段时必须三选一：在执行器里读它 / 登记消费
   模块 / 写明豁免原因。

历史教训：final_rate 在 damage 动作里解析了整整一个版本没人读
（v4.78 只能靠守卫挡）；本测试让这类键在单测阶段就暴露。
"""
from __future__ import annotations

import dataclasses
import re
import unittest
from pathlib import Path

ARENA = Path(__file__).resolve().parents[1]
if str(ARENA) not in __import__("sys").path:
    __import__("sys").path.insert(0, str(ARENA))

from battle_arena import action_specs, config  # noqa: E402

EXECUTOR_SOURCE = (ARENA / "battle_arena" / "action_executor.py").read_text(encoding="utf-8")

# 在别的模块消费的字段：字段 → 消费模块文件名（battle_arena/ 下）。
EXTERNAL_CONSUMERS: dict[str, tuple[str, ...]] = {
    # StateSpec 的字段大部分在 custom_skills._state_params（构建引擎参数）
    "state_candidates": ("custom_skills.py",),
    "loss_conditions": ("custom_skills.py", "skill_trigger_system.py"),
    "continuous_damage_coefficient": ("custom_skills.py",),
    "prepared": ("custom_skills.py",),
    "convert_round": ("custom_skills.py",),
    "uses": ("custom_skills.py",),
    "immune_state": ("action_executor.py",),
    "heal_ratio": ("custom_skills.py",),
    # v4.81 首轮核查登记（消费点均在 _state_params / builder）：
    "expires_phase": ("custom_skills.py",),
    "recovery_model": ("custom_skills.py",),
    "requirement": ("custom_skills.py",),
    "skill_type": ("custom_skills.py",),
    "skill_slot": ("custom_skills.py",),
    "skip_prepare_chance": ("custom_skills.py",),
    "activation_chance_increasement": ("custom_skills.py",),
    "commander_skip_prepare_chance": ("custom_skills.py",),
    "heal_attribute": ("custom_skills.py",),
    "dispel_chance": ("custom_skills.py",),
    "rate_kind": ("custom_skills.py",),
    "transfer_targets_resolved": ("custom_skills.py",),
    "refreshable": ("builder.py",),  # _register_reapply_declarations（v4.62 声明表）
    # v4.96 新键：消费点在对应参数构造 / 折算处。
    "round_decay": ("custom_skills.py", "damage_rules.py"),
    "block_probability": ("custom_skills.py",),  # DisarmStateParams 构造透传
    # v5.08 新键：consume_on_hit 在参数构造与消费钩子
    #（skill_trigger_system._consume_hit_charged_states）两处；v5.10 起
    # evasion 也支持（stage11_state_runtime 规避掷点后消耗）。
    "consume_on_hit": ("custom_skills.py", "skill_trigger_system.py",
                       "stage11_state_runtime.py"),
    # v5.09 新键：escort 透传 EscortStateParams.redirect_damage_types
    #（damage_rules.make_escort_damage_redirector 消费）。
    "redirect_damage_types": ("custom_skills.py", "damage_rules.py"),
    # v5.10 新键：state 动作 stack_group 透传 ArenaModifierParams
    #（action_executor instance 计数按组 + remove_state 过滤）。
    "stack_group": ("custom_skills.py", "action_executor.py"),
    # v5.35 新键：灼裂反击次数通道（custom_skills._state_params 构造
    # CounterStateParams.max_triggers，引擎 CounterSystem 每次反击后扣减）；
    # 玉玺的准备战法档发动率（参数构造 + activation_rules 消费两处）。
    "max_triggers": ("custom_skills.py",),
    "prepared_rate": ("custom_skills.py", "activation_rules.py"),
    # v5.35 P4：劈风的 prepared_only（参数构造 + activation_rules.applies_to）；
    # 祝福 arena_flat_reduction 的 amount 点数（参数构造 FlatReductionParams）。
    "prepared_only": ("custom_skills.py", "activation_rules.py"),
    "amount": ("custom_skills.py",),
    # v5.35 P2：闭月的 damage_share 分担者——share_sharer_target 在执行器
    # 施加时解析冻结为 share_sharer_id，后者在 custom_skills 构造参数时读取。
    "share_sharer_id": ("custom_skills.py",),
    # v5.35 P3：奸雄的「到持有者本人行动结束到期」——custom_skills 构造
    # ApplyStateEffect 时透传给引擎的 HOLDER_ACTION_END 生命周期。
    "expires_action_end": ("custom_skills.py",),
}

# 确实无法按名检索的豁免：原因必须具体。
EXEMPT: dict[str, str] = {
    # 原生概率参数的三兄弟键（v4.61）经 _execute_state 里
    # ``getattr(spec, f"{stem}_scaling"/"_cap"/"_floor")`` 动态消费
    # （NATIVE_CHANCE_FIELDS 循环：trigger_chance_odd / even /
    # skip_prepare_chance / commander_skip_prepare_chance / dispel_chance）。
    **{
        f"{stem}_{suffix}": "动态 getattr 消费（_execute_state 的 NATIVE_CHANCE_FIELDS 循环）"
        for stem in (
            "skip_prepare_chance",
            "trigger_chance_odd",
            "trigger_chance_even",
            "commander_skip_prepare_chance",
            "dispel_chance",
        )
        for suffix in ("scaling", "cap", "floor")
    },
    # v4.81 退役的旧通道：parse_state_spec 解析期报错，运行期恒为 None。
    "output_scaling": "旧通道已退役（v4.81 D2）：解析期报错，字段保留给 guard 改名提示路径",
}

# 参与检查的动作数据类（_execute_one 分发的全部动作 + 它们直接嵌套的
# 数据类）。config 的 Damage/State/Recovery 三个动作同在此列。
ACTION_CLASSES = (
    "DamageSpec", "StateSpec", "RecoverySpec",
    "HealByDamageActionSpec", "StackLayerDamageActionSpec",
    "RemoveStateActionSpec", "DistributeStateActionSpec",
    "RedirectNormalAttackActionSpec", "AttributeActionSpec",
    "SettleDotActionSpec", "StealActionSpec", "TransferActionSpec",
    "GroupActionSpec", "RepeatActionSpec", "RepeatPerDotTypeActionSpec",
    "ConditionalActionSpec", "AdvantageStateActionSpec",
    "DispelActionSpec", "CleanseActionSpec", "CopyStateActionSpec",
    "NormalAttackActionSpec", "CancelActiveSkillActionSpec",
    "ForceCastActionSpec", "LabelAttributeSpec",
)


def _classes():
    found = {}
    for module in (config, action_specs):
        for name in ACTION_CLASSES:
            cls = getattr(module, name, None)
            if cls is not None and dataclasses.is_dataclass(cls):
                found[name] = cls
    missing = set(ACTION_CLASSES) - set(found)
    assert not missing, f"动作数据类缺失：{sorted(missing)}"
    return found


def _module_source(filename: str) -> str:
    return (ARENA / "battle_arena" / filename).read_text(encoding="utf-8")


class ActionFieldConsumptionTests(unittest.TestCase):
    def test_every_action_field_is_consumed(self) -> None:
        problems = []
        for cls_name, cls in sorted(_classes().items()):
            for field in dataclasses.fields(cls):
                key = f"{cls_name}.{field.name}"
                if field.name in EXEMPT:
                    continue
                pattern = re.compile(rf"\.\s*{re.escape(field.name)}\b")
                quoted = re.compile(rf"[\"']{re.escape(field.name)}[\"']")
                if pattern.search(EXECUTOR_SOURCE) or quoted.search(EXECUTOR_SOURCE):
                    continue
                modules = EXTERNAL_CONSUMERS.get(field.name, ())
                if modules and any(
                    pattern.search(_module_source(m)) or quoted.search(_module_source(m))
                    for m in modules
                ):
                    continue
                problems.append(
                    f"{key}：action_executor.py 与登记的消费模块里都没读到它。"
                    "处理方式：在执行器里读它 / 登记 EXTERNAL_CONSUMERS / "
                    "写明 EXEMPT 豁免原因"
                )
        if problems:
            self.fail("\n".join(problems))


if __name__ == "__main__":
    unittest.main()
