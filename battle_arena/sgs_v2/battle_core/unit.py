from __future__ import annotations

from dataclasses import dataclass, field

from .enums import LineupPosition, TroopType


@dataclass(slots=True)
class UnitRuntime:
    """
    单位在“一场战斗内”的运行态。

    注意：
    - attack / defense / intelligence / speed 是基础值；最终属性由 AttributeSystem 统一计算。
    - troops 的实际增减只能由 TroopSystem 执行。
    - lineup_position 明确表示主将/第一副将/第二副将。
    - is_commander 仅保留为兼容字段，真实主将身份统一由 lineup_position 决定。
    - level / morale / troop_type 供基础伤害公式读取；默认值保持旧构造调用兼容。
    - intelligence 使用 keyword-only 字段，避免改变旧的 UnitRuntime 位置参数含义。
    - special_troop_id: 进阶特殊兵种身份标识 (Stage14).
    """

    unit_id: str
    name: str
    team_id: str

    max_troops: int
    troops: int

    attack: float
    defense: float
    speed: float

    is_commander: bool = False
    lineup_position: LineupPosition | None = None

    level: int = 50
    morale: int = 100
    troop_type: TroopType | None = None
    special_troop_id: str | None = field(default=None, kw_only=True)
    intelligence: float | None = field(default=None, kw_only=True)
    troop_aptitude: str | None = field(default=None, kw_only=True)
    wounded_troops: int | None = field(default=None, kw_only=True)
    advancement_stars: int = field(default=0, kw_only=True)
    military_books_active: bool = field(default=False, kw_only=True)
    # v5.38（本地口径）：典藏 / 动态皮肤激活标记。不计入 advancement_stars
    # 本身（仍 0–5），只进入 effective_advancement_stars（进阶增伤 / 进阶
    # 减伤 / 治疗加成各按 +1 次进阶计，上限 7）。框架装配时从
    # GeneralConfig.collection_skin / dynamic_skin 传入。
    collection_skin: bool = field(default=False, kw_only=True)
    dynamic_skin: bool = field(default=False, kw_only=True)
    faction: str | None = field(default=None, kw_only=True)
    # 实时属性明文存储（v4.87，本地补丁）：面板 + 生效属性状态修饰后的
    # 当前值，由框架更新器在每次属性变化（施加/移除/失效翻转）时重算
    # 写入；AttributeSystem._get 优先直读。None = 未初始化（引擎独立
    # 用例），读取回落现算。
    realtime_attributes: dict[str, float] | None = field(
        default=None, kw_only=True, repr=False
    )
    # v5.35（装备阶段返工）：政治 / 魅力基值进入运行态。此前 AttributeSystem
    # 的 get_attribute 对这两维拿不到基值（恒 None），属性状态修饰对
    # targeting / scaling 的读取方不可见、状态生命周期快照出不了数值。
    # 框架装配时把快照表基值写入这两个字段（None = 引擎直连用例，保持
    # 旧行为）；实时值仍由 AttributeSystem 统一计算（基值 + 生效中的
    # 属性状态修饰）。
    charisma: float | None = field(default=None, kw_only=True)
    politics: float | None = field(default=None, kw_only=True)
    _wounded_pool_authoritative: bool = field(default=False, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.troop_aptitude is not None and self.troop_aptitude not in ("S", "A", "B", "C"):
            raise ValueError("troop_aptitude must be S/A/B/C or None for current troop type")
        if self.faction is not None and (not isinstance(self.faction, str) or not self.faction.strip() or self.faction != self.faction.strip()):
            raise ValueError("faction must be a nonblank normalized string or None")
        if not self.unit_id:
            raise ValueError("unit_id cannot be empty")
        if not self.team_id:
            raise ValueError("team_id cannot be empty")
        if self.max_troops <= 0:
            raise ValueError("max_troops must be > 0")
        if not 0 <= self.troops <= self.max_troops:
            raise ValueError("troops must be within [0, max_troops]")
        if self.level <= 0:
            raise ValueError("level must be > 0")
        if not 0 <= self.morale <= 100:
            raise ValueError("morale must be within [0, 100]")
        if self.intelligence is not None and self.intelligence < 0:
            raise ValueError("intelligence must be >= 0")
        if self.charisma is not None and self.charisma < 0:
            raise ValueError("charisma must be >= 0")
        if self.politics is not None and self.politics < 0:
            raise ValueError("politics must be >= 0")
        wounded_supplied = self.wounded_troops is not None
        if self.wounded_troops is None:
            # Compatibility for externally constructed mid-battle snapshots:
            # absent explicit pool data, initialize from missing troops. This remains
            # migration-only until a canonical TroopSystem mutation claims authority.
            self.wounded_troops = self.max_troops - self.troops
        self._wounded_pool_authoritative = wounded_supplied
        if isinstance(self.wounded_troops, bool) or not isinstance(self.wounded_troops, int):
            raise TypeError("wounded_troops must be an int or None")
        if not 0 <= self.wounded_troops <= self.max_troops - self.troops:
            raise ValueError("wounded_troops must be within [0, missing_troops]")
        if isinstance(self.advancement_stars, bool) or not isinstance(self.advancement_stars, int):
            raise TypeError("advancement_stars must be an int")
        if not 0 <= self.advancement_stars <= 5:
            raise ValueError("advancement_stars must be within [0, 5]")
        if not isinstance(self.military_books_active, bool):
            raise TypeError("military_books_active must be a bool")
        if not isinstance(self.collection_skin, bool):
            raise TypeError("collection_skin must be a bool")
        if not isinstance(self.dynamic_skin, bool):
            raise TypeError("dynamic_skin must be a bool")

        if self.lineup_position is None and self.is_commander:
            self.lineup_position = LineupPosition.COMMANDER

        if self.lineup_position is not None:
            self.is_commander = self.lineup_position is LineupPosition.COMMANDER

    @property
    def is_alive(self) -> bool:
        return self.troops > 0

    @property
    def effective_advancement_stars(self) -> int:
        """有效进阶数（v5.38）：进阶数 + 典藏 +1 + 动态 +1，上限 7。

        仅用于进阶增伤、进阶减伤与治疗加成三个乘区；``advancement_stars``
        本身的含义（进阶数，0–5）与其余用途（战法 ``ADVANCEMENT`` 来源加成、
        自由属性点等）不变。
        """

        return min(
            7,
            self.advancement_stars + int(self.collection_skin) + int(self.dynamic_skin),
        )

    def snapshot(self) -> dict[str, object]:
        return {
            "unit_id": self.unit_id,
            "name": self.name,
            "team_id": self.team_id,
            "faction": self.faction,
            "max_troops": self.max_troops,
            "troops": self.troops,
            "attack": self.attack,
            "defense": self.defense,
            "intelligence": self.intelligence,
            "speed": self.speed,
            "is_commander": self.is_commander,
            "lineup_position": (
                self.lineup_position.name if self.lineup_position is not None else None
            ),
            "level": self.level,
            "morale": self.morale,
            "troop_type": self.troop_type.value if self.troop_type is not None else None,
            "troop_aptitude": self.troop_aptitude,
            "special_troop_id": self.special_troop_id,
            "wounded_troops": self.wounded_troops,
            "advancement_stars": self.advancement_stars,
            "military_books_active": self.military_books_active,
            "is_alive": self.is_alive,
        }


def effective_advancement_stars(unit: object) -> int:
    """读一个对象的有效进阶数（鸭子兼容版）。

    引擎调用点统一经本函数取值：真实 ``UnitRuntime`` 用它的
    ``effective_advancement_stars`` 属性；鸭子对象（测试替身 / 兼容快照）
    没有 collection_skin / dynamic_skin 字段时按 False 处理，回落为
    ``advancement_stars`` 本身——与 v5.38 之前的行为一致。
    """

    if unit is None:
        return 0
    if isinstance(unit, UnitRuntime):
        return unit.effective_advancement_stars
    stars = int(getattr(unit, "advancement_stars", 0) or 0)
    collection = bool(getattr(unit, "collection_skin", False))
    dynamic = bool(getattr(unit, "dynamic_skin", False))
    return min(7, stars + int(collection) + int(dynamic))
