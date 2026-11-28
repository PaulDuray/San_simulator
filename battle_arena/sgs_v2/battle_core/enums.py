from __future__ import annotations

from enum import Enum, IntEnum


class BattlePhase(str, Enum):
    PRE_BATTLE = "PRE_BATTLE"
    ROUND_START = "ROUND_START"
    ACTION_ORDER = "ACTION_ORDER"
    UNIT_ACTION_START = "UNIT_ACTION_START"
    UNIT_ACTION = "UNIT_ACTION"
    UNIT_ACTION_END = "UNIT_ACTION_END"
    ROUND_END = "ROUND_END"
    BATTLE_END = "BATTLE_END"


class BattleEndReason(str, Enum):
    COMMANDER_DEFEATED = "COMMANDER_DEFEATED"
    MAX_ROUNDS = "MAX_ROUNDS"
    DRAW = "DRAW"


class LineupPosition(IntEnum):
    """武将在队伍中的固定阵容位置，也是确定性结算的默认顺序。"""

    COMMANDER = 0
    DEPUTY_1 = 1
    DEPUTY_2 = 2


class TroopType(str, Enum):
    """单位当前兵种。

    当前基础兵刃公式只确认了枪兵与骑兵之间的克制倍率；
    其余已检验组合暂按 1.0 处理。
    """

    CAVALRY = "CAVALRY"
    SHIELD = "SHIELD"
    BOW = "BOW"
    SPEAR = "SPEAR"
    SIEGE = "SIEGE"


class DamageType(str, Enum):
    """伤害性质，同时决定 DamageSystem 使用哪一种基础伤害公式。"""

    WEAPON = "WEAPON"          # 兵刃伤害：基础兵刃伤害 × coefficient
    STRATEGY = "STRATEGY"      # 谋略伤害：基础谋略伤害 × coefficient
    # 无属性伤害（2026-11-28 密计诛逆斩杀口径，本地扩展）：基础伤害只有兵力
    # 伤害、无属性伤害；既非兵刃也非谋略——会心/奇谋、倒戈/攻心不参与，
    # 只匹配兵刃/谋略的类型增减伤不生效，通用增减伤/保底/浮动/看破等照常。
    ATTRIBUTELESS = "ATTRIBUTELESS"


class DamageSourceType(str, Enum):
    """伤害来源维度，与兵刃/谋略的伤害性质相互独立。"""

    NORMAL_ATTACK = "NORMAL_ATTACK"
    SKILL = "SKILL"
    CONTINUOUS = "CONTINUOUS"
    COUNTER = "COUNTER"
    # 铁索连环反馈（本地口径 2026-11-14）：固定基础伤害走完整管线。
    CHAIN_TRUE_FEEDBACK = "CHAIN_TRUE_FEEDBACK"


class DamageCalculationBasis(str, Enum):
    """伤害计算基础 (STAGE8_ADDENDUM §4, STAGE10.md §5)."""

    LIVE_RUNTIME = "LIVE_RUNTIME"
    FROZEN_APPLICATION = "FROZEN_APPLICATION"


CalculationBasis = DamageCalculationBasis

