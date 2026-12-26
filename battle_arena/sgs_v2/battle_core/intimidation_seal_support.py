from __future__ import annotations

"""威慑封禁查询支持（2026-11-28 v4.57 本地重写）。

威慑口径（引擎本地重写）：威慑使持有者的一个非阵法战法在持续时间内失效——

- **战法失效**：触发器不发动（框架 ``_fire`` 闸门查 ``is_skill_sealed``）、
  引擎原生主动/突击不能施放（provider 渠道，沿用既有压制）；
- **来源暂停**：被封战法已施加给任何人（含队友与自身）的状态暂停
  （``state_source_seals`` 经 state_effectiveness 来源适配器生效），
  威慑到期/被净化后自动恢复；
- **自豁免**：威慑实例自身不参与"来源被封则暂停"，镜像互封时评估不递归。

v5.34（破坏禁用装备特技，用户裁决：装备的加成不能被驱散，只能被破坏
禁用）：持有者身上有生效中的破坏（equipment_disable）时，其全部装备槽
战法视同被封——``is_skill_sealed`` 对装备槽返回破坏判定；
``state_source_seals`` 对"来源槽位是装备槽且来源单位被破坏"的状态实例
返回破坏实例作压制原因（结构与威慑封印一致，消费方按实例引用跟踪，
破坏解除后自动恢复）。装备槽不在威慑可封池，两条封印来源互不干扰。
v5.35（装备阶段）：装备属性状态（来源 ``equipment:<item_id>`` 合成
ID、无 SkillRuntime）经 ``resolve_source_provider_keys`` 的前缀分支
同样接入破坏封印。

本模块只依赖身份与运行时类型，供引擎 integration / lifecycle 与框架共用。
"""

from .official_state_catalog import OfficialStateId
from .skill_runtime import SkillSlot, is_equipment_slot

INTIMIDATION_STATE_ID = OfficialStateId.INTIMIDATION.value
# v5.34：破坏状态 ID（施加与战报标签沿用既有口径，见 report.py「破坏」）。
EQUIPMENT_DISABLE_STATE_ID = OfficialStateId.EQUIPMENT_DISABLE.value


def provider_key(owner_id, skill_slot, skill_id):
    """规范化的 provider 键 ``(owner_id, slot_int, skill_id)``；非法输入返回 None。"""

    if not owner_id or not skill_id or skill_slot is None:
        return None
    try:
        slot_value = int(skill_slot)
    except (TypeError, ValueError):
        return None
    return (str(owner_id), slot_value, str(skill_id))


def effective_intimidation_keys(context, policy, owner_id):
    """owner_id 身上生效中的威慑所绑定的战法键集合。"""

    if policy is None or not owner_id:
        return frozenset()
    keys = set()
    for instance in policy.effective_instances(context, owner_id, INTIMIDATION_STATE_ID):
        ref = getattr(instance, "bound_provider_ref", None)
        if ref is None:
            continue
        key = provider_key(ref.owner_id, ref.skill_slot, ref.skill_id)
        if key is not None:
            keys.add(key)
    return frozenset(keys)


def equipment_disabled(context, policy, owner_id) -> bool:
    """owner_id 身上是否存在生效中的破坏（equipment_disable）状态（v5.34）。

    破坏禁用持有者的全部装备槽战法（触发器不发动、已施加的状态暂停）；
    policy 缺省或 owner_id 为空 → False。
    """

    if policy is None or not owner_id:
        return False
    return bool(
        policy.effective_instances(context, owner_id, EQUIPMENT_DISABLE_STATE_ID)
    )


def _runtime_provider_key(context, owner_id, slot_value):
    try:
        slot = SkillSlot(int(slot_value))
    except (TypeError, ValueError):
        return None
    runtime = context.skill_runtimes.get(owner_id, slot)
    if runtime is None:
        return None
    return provider_key(owner_id, slot, runtime.definition.skill_id)


def resolve_source_provider_keys(context, instance):
    """状态来源战法的 provider 键（元组，通常 0/1 个）。

    先按（来源单位, 槽位）核对战法 ID（``use_source_as_actor`` 等执行者
    ≠ 拥有者的场景）；对不上再在来源单位同队伍内按战法 ID 回退定位
    （同一槽位+战法 ID 在同队内唯一）。

    v5.35（装备阶段）：装备属性状态没有对应 SkillRuntime——来源战法 ID
    是 ``equipment:<item_id>`` 合成 ID（builder 装备处理器施加，每件装备
    一个来源以便属性按件叠加）。这类来源在函数开头直接合成 provider 键，
    供 ``state_source_seals`` 的破坏（equipment_disable）封印判定使用：
    持有者被破坏时属性状态随装备特技一起暂停，解除后自动恢复。
    """

    skill_id = instance.source_skill_id
    if not skill_id or not instance.source_id:
        return ()
    skill_id = str(skill_id)
    if skill_id.startswith("equipment:"):
        slot_raw = instance.source_skill_slot
        try:
            slot_value = (
                int(slot_raw) if slot_raw is not None else int(SkillSlot.EQUIPMENT_1)
            )
        except (TypeError, ValueError):
            slot_value = int(SkillSlot.EQUIPMENT_1)
        return ((str(instance.source_id), slot_value, skill_id),)
    slot_raw = instance.source_skill_slot
    if slot_raw is not None:
        candidate = _runtime_provider_key(context, instance.source_id, slot_raw)
        if candidate is not None and candidate[2] == skill_id:
            return (candidate,)
    unit = context.units.get(instance.source_id)
    team_id = getattr(unit, "team_id", None)
    if not team_id:
        return ()
    resolved = []
    for other in context.units.values():
        if getattr(other, "team_id", None) != team_id:
            continue
        for slot_value in (0, 1, 2):
            candidate = _runtime_provider_key(context, other.unit_id, slot_value)
            if candidate is not None and candidate[2] == skill_id:
                resolved.append(candidate)
    return tuple(dict.fromkeys(resolved))


def state_source_seals(context, policy, instance):
    """压制该状态实例的封印实例列表（来源战法被封 → 状态暂停）。

    返回值为状态实例元组：威慑封印返回绑定该来源战法的**威慑实例**；
    v5.34 起来源槽位是装备槽且来源单位处于生效中的破坏时，返回来源
    单位身上的**破坏实例**（消费方按 instance_id + 生效代次跟踪压制
    原因，破坏解除后自动恢复；结构与威慑封印一致，引擎与框架两侧的
    消费点无需区分）。威慑实例自身豁免；无来源战法不参与。
    递归守卫：来源封禁查询会嵌套评估其它状态实例（威慑→伪报适配器→
    伪报状态→本查询），而引擎每次 ``evaluate_state`` 都开新会话无跨层
    记忆——同一实例重入时直接返回空，防死递归；嵌套层的近似只影响
    中间有效性判定，消费方顶层评估仍取完整结果。
    """

    if instance.state_id == INTIMIDATION_STATE_ID or policy is None:
        return ()
    if not instance.source_skill_id:
        return ()
    guard = (getattr(context, "metadata", None) or {}).setdefault(
        "_intimidation_seal_guard", set()
    )
    instance_key = instance.instance_id
    if instance_key in guard:
        return ()
    guard.add(instance_key)
    try:
        seals = []
        for source_key in resolve_source_provider_keys(context, instance):
            for ws in policy.effective_instances(
                context, source_key[0], INTIMIDATION_STATE_ID
            ):
                ref = getattr(ws, "bound_provider_ref", None)
                if ref is None:
                    continue
                if provider_key(
                    ref.owner_id, ref.skill_slot, ref.skill_id
                ) == source_key:
                    seals.append(ws)
            # v5.34（破坏禁用装备特技）：来源槽位是装备槽且来源单位被
            # 破坏 → 该状态暂停。装备槽不在威慑可封池（见
            # intimidation_eligible_provider_pool），两条封印来源互不重叠。
            if is_equipment_slot(source_key[1]) and equipment_disabled(
                context, policy, source_key[0]
            ):
                seals.extend(
                    policy.effective_instances(
                        context, source_key[0], EQUIPMENT_DISABLE_STATE_ID
                    )
                )
        return tuple(seals)
    finally:
        guard.discard(instance_key)


def is_skill_sealed(context, policy, owner_id, skill_id, skill_slot=None) -> bool:
    """owner_id 的战法是否被封；slot 缺省时按战法 ID 匹配（仅威慑）。

    威慑封印：战法被生效中的威慑绑定。v5.34（破坏禁用装备特技）：slot
    是装备槽时只判破坏——装备槽不在威慑可封池，持有者处于生效中的
    破坏即视同被封（解除后自动恢复）。
    """

    if skill_slot is not None and is_equipment_slot(skill_slot):
        return equipment_disabled(context, policy, owner_id)
    keys = effective_intimidation_keys(context, policy, owner_id)
    if not keys:
        return False
    if skill_slot is not None:
        return provider_key(owner_id, skill_slot, skill_id) in keys
    return any(key[2] == str(skill_id) for key in keys)


def iter_states_sourced_by(context, owner_id=None, provider_key=None):
    """遍历来源战法属于 owner_id（或精确匹配 provider_key）的状态实例。

    威慑实例自身不参与（自豁免口径）。
    """

    target_key = tuple(provider_key) if provider_key is not None else None
    for instance in context.states.find():
        if instance.state_id == INTIMIDATION_STATE_ID:
            continue
        if not instance.source_skill_id:
            continue
        for source_key in resolve_source_provider_keys(context, instance):
            if owner_id is not None and source_key[0] != owner_id:
                continue
            if target_key is not None and source_key != target_key:
                continue
            yield instance
            break
