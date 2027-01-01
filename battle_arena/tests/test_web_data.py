# -*- coding:utf-8 -*-
"""网页端目录与请求转换测试。"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any

from battle_arena.config import ConfigError, parse_config
from battle_arena.general_progression import (
    default_battle_state,
    load_general_configs,
)
from battle_arena.web_data import (
    DATA_DIR,
    attributes_at_level,
    build_battle_config,
    build_catalog,
    delete_portrait,
    library_payload,
    list_portraits,
    load_portrait_file,
    run_web_battle,
    save_portrait,
    select_portrait,
    set_skin_flag,
    set_troop_treasure,
    update_general,
    update_general_config,
)


def battle_request(**overrides) -> dict:
    request = {
        "seed": 7,
        "max_rounds": 2,
        "teams": [
            {
                "generals": [
                    {"uid": "my_shield_commander", "troops": 3000},
                    {"uid": "my_shield_deputy", "troops": 2700},
                ]
            },
            {
                "generals": [
                    {"uid": "trial_cavalry_commander", "troops": 3000},
                    {"uid": "trial_bow_deputy", "troops": 2700},
                ]
            },
        ],
    }
    request.update(overrides)
    return request


class WebDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = build_catalog()

    def test_catalog_loads_normalized_data(self) -> None:
        self.assertGreaterEqual(len(self.catalog.generals), 55)
        self.assertGreaterEqual(len(self.catalog.skills), 68)
        self.assertEqual(len(self.catalog.bonds), 2)

        groups = {group["id"]: group for group in self.catalog.meta["groups"]}
        self.assertEqual(groups["main"]["label"], "三战")
        self.assertEqual(groups["custom"]["label"], "自定义")
        self.assertEqual(groups["test"]["label"], "测试")
        # v4.64：分组顺序 main → custom → test；custom = 自创武将/战法。
        # v5.18：拓印组条件性出现（本机有拓印战法时插入 'tuo'）——剥掉后
        # 比对，其余组保持固定顺序。
        group_ids = [
            group["id"] for group in self.catalog.meta["groups"]
            if group["id"] != "tuo"
        ]
        self.assertEqual(group_ids, ["main", "custom", "test"])
        self.assertGreaterEqual(
            (groups["main"]["generals"], groups["main"]["skills"]),
            (11, 28),
        )
        # v5.39 P4：ST曹彰 + 五兵之烈 入自定义组：12/18 -> 13/19。
        # v5.40：刘秀 / 大陨石术改归自定义组（用户 2026-12-29 裁决）：13/19 -> 14/20。
        # v5.41：虎踞零陵 / 因粮于敌 入自定义组（slgsim 三战数据站查不到，
        # 归自定义、只作为可携带战法）：14/20 -> 14/22。
        self.assertEqual((groups["custom"]["generals"], groups["custom"]["skills"]), (14, 22))
        # v4.69：测试库占位战法 arena_assault_strike（旧“一骑当千”）删除，测试战法 40 → 39。
        # 本轮删除与主库重名的 4 名示例队伍武将及其专属测试战法 5 条：39 将 / 34 战法。
        self.assertEqual((groups["test"]["generals"], groups["test"]["skills"]), (39, 34))
        for general in self.catalog.generals:
            self.assertIn(general["group"], {"main", "custom", "test"})
            self.assertTrue(general["group_label"])
        for skill in self.catalog.skills:
            # v5.18：拓印战法条件性归入 'tuo' 组。
            self.assertIn(skill["group"], {"main", "custom", "test", "tuo"})
            self.assertTrue(skill["group_label"])

        general = self.catalog.generals_by_uid["my_shield_commander"]
        self.assertEqual(general["inherent_skill_uid"], "custom:my_command_guard")
        self.assertEqual(
            general["carried_skill_uids"],
            ["custom:test_troop_shield", "custom:test_formation_shield"],
        )
        ex_lv_bu = self.catalog.generals_by_uid["ex_lv_bu"]
        self.assertEqual(ex_lv_bu["name"], "EX吕布")
        self.assertEqual(ex_lv_bu["inherent_skill_uid"], "custom:yuan_men_she_ji")
        # v4.64：自创成员归「自定义」组，卡片来源标签统一「自定义」，
        # 原 source 值保留作追溯。
        self.assertEqual(ex_lv_bu["group"], "custom")
        self.assertEqual(ex_lv_bu["source_title"], "自定义")
        self.assertEqual(ex_lv_bu["source"], "wushuang_qi")
        self.assertEqual(
            self.catalog.skills_by_uid["custom:my_control"]["name"], "喝止"
        )
        self.assertEqual(
            self.catalog.skills_by_uid["custom:my_control"]["restriction_text"],
            None,
        )

    def test_custom_group_membership(self) -> None:
        """v4.64：自定义分组的确切成员清单与来源标签（用户 2026-11-29 指定；
        v4.83 增补刘宏 / 操权御衡——用户 2026-12-05 批准；
        v4.86 增补 ST马超 / 血溅黄砂 / 先驱突击——用户 2026-12-06 批准；
        v5.08 增补 ST神吕布 / ST典韦 / ST马岱及三自带——用户 2026-12-17 批准；
        v5.10 增补百战无怯 / 垒实迎击——用户 2026-12-17 批准；
        v5.11 增补 ST卫瓘 / ST孙坚 / ST于禁及三自带——用户 2026-12-18 批准；
        v5.39 P4 增补 ST曹彰 / 五兵之烈——用户 2026-12-28 裁决归自定义组；
        v5.40：刘秀 / 大陨石术改归自定义组（用户 2026-12-29 裁决））。"""
        custom_general_uids = {
            "ex_lv_bu", "ex_chen_gong", "ex_gao_shun", "ex_zhao_yun", "liu_hong",
            "st_ma_chao", "st_shen_lv_bu", "st_dian_wei", "st_ma_dai",
            "st_wei_guan", "st_sun_jian", "st_yu_jin", "st_cao_zhang", "liu_xiu",
        }
        custom_skill_ids = {
            "yuan_men_she_ji", "ming_ce_lian_huan", "zhi_jun_yan_ming",
            "qi_jin_qi_chu", "zhuang_wang_duo_qi", "bing_zhou_tu_qi",
            "qiong_zhi_meng_da", "cao_quan_yu_heng", "da_yun_shi_shu",
            "st_xue_jian_huang_sha", "st_xian_qu_tu_ji",
            "st_tian_xia_wu_shuang", "st_she_shen_wei_zhu", "st_feng_ling_hu_shu",
            "st_bai_zhan_wu_qie", "st_lei_shi_ying_ji",
            "st_chi_jie_zhen_xi", "st_yong_zhi_gang_yi", "st_dang_di_zhi_jue", "st_wu_bing_zhi_lie",
            "hu_ju_ling_ling", "yin_liang_yu_di",
        }
        in_group = {
            general["uid"]
            for general in self.catalog.generals
            if general["group"] == "custom"
        }
        self.assertEqual(in_group, custom_general_uids)
        for general in self.catalog.generals:
            if general["uid"] in custom_general_uids:
                self.assertEqual(general["source_title"], "自定义")
        in_group = {
            skill["id"]
            for skill in self.catalog.skills
            if skill["group"] == "custom"
        }
        self.assertEqual(in_group, custom_skill_ids)
        for skill in self.catalog.skills:
            if skill["id"] in custom_skill_ids:
                self.assertEqual(skill["source_title"], "自定义")

    def test_library_payload_does_not_expose_definitions(self) -> None:
        payload = library_payload(self.catalog)
        self.assertGreaterEqual(len(payload["generals"]), 55)
        for skill in payload["skills"]:
            self.assertNotIn("definition", skill)
            self.assertIsInstance(skill["tags"], dict)
            self.assertTrue(skill["tag_list"])
        self.assertNotIn("presets", payload)

    def test_skill_config_supplies_description_and_tags(self) -> None:
        skill = self.catalog.skills_by_id["two_phase_strike"]
        self.assertIn("准备1回合", skill["description"])
        self.assertEqual(skill["tags"]["effect"], ["伤害", "控制"])
        self.assertEqual(skill["tags"]["damage_type"], ["兵刃"])
        self.assertEqual(skill["tags"]["target"], ["敌军"])
        self.assertEqual(skill["tags"]["scope"], ["全体"])
        self.assertEqual(skill["tags"]["control"], ["缴械"])
        self.assertIn("缴械", skill["tag_list"])

        heal = self.catalog.skills_by_id["my_active_heal"]
        self.assertEqual(heal["tags"]["buff"], ["兵力恢复"])
        self.assertIn("兵力恢复", heal["tag_list"])

        dot = self.catalog.skills_by_id["my_strategy_dot"]
        self.assertEqual(dot["tags"]["damage_state"], ["灼烧"])
        self.assertEqual(dot["tags"]["damage_type"], ["谋略"])

    def test_skill_config_is_optional_for_old_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            (data_dir / "skill_config.json").unlink()
            catalog = build_catalog(data_dir)
            skill = catalog.skills_by_id["two_phase_strike"]
            self.assertIn("准备1回合", skill["description"])
            self.assertEqual(skill["tag_list"], [])
            self.assertEqual(set(skill["tags"]), {
                "effect", "damage_type", "damage_state", "target",
                "scope", "control", "buff", "debuff",
            })

    def test_catalog_skills_expose_activation_chance_only(self) -> None:
        # v4.37 数据键改名（activation_rate → activation_chance）：网页目录
        # 只允许出现新键；前端 percent() 对缺失键显示“—”，键名漂移会让
        # 发动概率整列失效，因此把契约锁在这里。
        for skill in self.catalog.skills_by_id.values():
            with self.subTest(skill=skill["id"]):
                self.assertNotIn("activation_rate", skill)
                chance = skill["activation_chance"]
                self.assertIsInstance(chance, float)
                self.assertGreaterEqual(chance, 0.0)
                self.assertLessEqual(chance, 1.0)
        # 非主动/突击类型缺省 1.0（网页显示 100%），且库里确实有带概率的战法。
        troop = self.catalog.skills_by_id["xiang_bing"]
        self.assertEqual(troop["activation_chance"], 1.0)
        self.assertLess(
            min(skill["activation_chance"] for skill in self.catalog.skills_by_id.values()),
            1.0,
        )

    def test_frontend_reads_the_renamed_activation_key(self) -> None:
        # 前端（零依赖原生 JS，无独立测试环境）与数据键的防漂移检查：
        # app.js 读 activation_chance，不允许再出现旧键 activation_rate。
        app_js = (DATA_DIR.parent / "battle_arena" / "web" / "app.js").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("activation_rate)", app_js)
        self.assertNotIn("activation_rate ", app_js)
        self.assertIn("activation_chance", app_js)
        # 武将标签（仙人 / 蛮族）渲染在列传页，读取接口透传的两个布尔字段。
        self.assertIn("generalTagChips", app_js)
        self.assertIn("GENERAL_TAG_DEFS", app_js)
        # 兵种宝物（v4.54）：入口、逐字文案与关闭口径静态锁定。
        self.assertIn('data-action="open-treasure-modal"', app_js)
        self.assertIn("兵种宝物", app_js)
        self.assertIn("点击选择武将", app_js)
        self.assertIn("该武将已装备兵种宝物", app_js)
        self.assertIn("适性为S，无法提升", app_js)
        self.assertIn("适性，无法提升", app_js)
        self.assertIn("kind === 'troop-treasure'", app_js)
        self.assertIn("aptitude-arrow", app_js)
        self.assertIn("兵种宝物：", app_js)
        styles_css = (DATA_DIR.parent / "battle_arena" / "web" / "styles.css").read_text(
            encoding="utf-8"
        )
        for var in ("--apt-s", "--apt-a", "--apt-b", "--apt-c", "--apt-none"):
            self.assertIn(var, styles_css)
        self.assertIn(".aptitude-arrow", styles_css)
        self.assertIn(".treasure-panel", styles_css)
        self.assertIn(".library-head-actions", styles_css)
        # 适性配色只允许"等级 → 颜色"一处来源（2026-11-27 用户反馈：详情页
        # 主题层曾按兵种着色盖住等级配色）。等级类只允许设定文字色变量，
        # 不允许硬编码颜色；主题层不允许再按兵种（aptitude-type-*）配色。
        self.assertNotIn("aptitude-type-cavalry", styles_css)
        self.assertNotIn("--aptitude-text: #", styles_css)
        self.assertNotIn("border-color: rgba(232, 150, 74", styles_css)

    def test_builder_card_direct_troop_controls_and_normal_attack_stats(self) -> None:
        app_js = (DATA_DIR.parent / "battle_arena" / "web" / "app.js").read_text(
            encoding="utf-8"
        )
        self.assertIn('data-action="edit-troop-number"', app_js)
        self.assertIn("data-troop-inline", app_js)
        self.assertIn("data-troop-range", app_js)
        self.assertIn('step="1"', app_js)
        self.assertIn("Math.round(numeric), 1, maxTroops", app_js)
        self.assertIn("renderNormalAttackSlot", app_js)
        self.assertIn("normal-attack-slot", app_js)
        self.assertIn("normal_attack_recovery", app_js)
        self.assertNotIn('data-action="toggle-troop"', app_js)
        self.assertNotIn("sync-troops", app_js)
        self.assertNotIn("troop-editor", app_js)

        styles_css = (DATA_DIR.parent / "battle_arena" / "web" / "styles.css").read_text(
            encoding="utf-8"
        )
        self.assertIn(".team-cards > .general-card { height: 100%; }", styles_css)
        self.assertIn("grid-template-columns: auto minmax(0, 1fr);", styles_css)
        self.assertIn("input.troop-bar::-webkit-slider-runnable-track", styles_css)
        self.assertIn(".skill-badge.is-normal-attack", styles_css)
        self.assertNotIn(".troop-type-pill .troop-glyph", styles_css)

    def test_landscape_center_column_scales_continuously(self) -> None:
        styles_css = (DATA_DIR.parent / "battle_arena" / "web" / "styles.css").read_text(
            encoding="utf-8"
        )
        landscape = "@media (orientation: landscape) and (min-width: 700px) {"
        portrait = "@media (orientation: portrait), (max-width: 699px) {"
        self.assertIn(landscape, styles_css)
        self.assertLess(styles_css.index(landscape), styles_css.index(portrait))
        self.assertIn("--center-column-width: clamp(88px, 10vw, 144px);", styles_css)
        self.assertIn("--battle-button-size: clamp(80px, 7.8vw, 112px);", styles_css)
        self.assertIn("--seed-field-width: clamp(88px, 7.5vw, 108px);", styles_css)
        self.assertIn("width: var(--center-column-width);", styles_css)
        self.assertIn("width: var(--battle-button-size);", styles_css)
        self.assertIn("height: var(--battle-button-size);", styles_css)
        self.assertIn("width: var(--seed-field-width);", styles_css)
        self.assertIn("font-size: clamp(16px, 1.7vw, 24px);", styles_css)
        self.assertIn("height: 24px;", styles_css)
        self.assertIn("font-variant-numeric: tabular-nums;", styles_css)
        self.assertIn("gap: clamp(6px, 0.8vw, 10px);", styles_css)

    def test_team_config_and_quick_apply_frontend_contract(self) -> None:
        app_js = (DATA_DIR.parent / "battle_arena" / "web" / "app.js").read_text(
            encoding="utf-8"
        )
        for action in (
            "toggle-team-actions",
            "open-team-selector",
            "clear-team",
            "open-team-config",
            "team-config-create",
            "team-config-pick-general",
            "apply-saved-team",
        ):
            self.assertIn(f'data-action="{action}"', app_js)
        self.assertIn("fetch('/api/teams')", app_js)
        self.assertIn("'/api/teams/delete'", app_js)
        self.assertIn("carried_skill_uids", app_js)
        self.assertIn("'team-config-pick-skill'", app_js)
        self.assertIn("teamEntryReady", app_js)
        self.assertIn("builderSlotsForTeamEntry", app_js)
        card = app_js.split("function renderTeamConfigSlot", 1)[1].split(
            "function renderTeamConfigModal", 1
        )[0]
        self.assertNotIn("skill-stats-row", card)
        self.assertNotIn("normal-attack", card)
        self.assertNotIn("generalLevel", card)

        styles_css = (DATA_DIR.parent / "battle_arena" / "web" / "styles.css").read_text(
            encoding="utf-8"
        )
        self.assertIn(".ivory-paper-btn", styles_css)
        self.assertIn(".ivory-paper-toggle", styles_css)
        self.assertIn(".visibility-toggle .vis-half.is-active", styles_css)
        self.assertIn(".library-head.is-general-library .library-head-actions", styles_css)
        self.assertIn("flex-direction: row;", styles_css)
        self.assertIn("grid-column: 1 / -1;", styles_css)

    def test_music_and_modular_settings_frontend_contract(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        index_html = (web_dir / "index.html").read_text(encoding="utf-8")
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
        self.assertIn('data-music-action="toggle-menu"', index_html)
        self.assertIn('data-music-action="play"', index_html)
        self.assertIn('data-music-action="pause"', index_html)
        self.assertIn('id="music-import-input"', index_html)
        self.assertIn("fetch('/api/music')", app_js)
        self.assertIn("/api/music/import?filename=", app_js)
        self.assertIn("/api/music/open-folder", app_js)
        self.assertIn("showSaveFilePicker", app_js)
        self.assertIn("state.music.index + 1", app_js)
        self.assertIn("renderVersionSettings", app_js)
        self.assertIn("renderMusicSettings", app_js)
        self.assertNotIn('class="settings-card"', app_js)
        for action in ("music-open", "music-import", "music-export", "settings-section"):
            self.assertIn(f'data-action="{action}"', app_js)
        self.assertIn(".settings-layout", styles_css)
        self.assertIn("grid-template-columns: minmax(100px, 1fr) minmax(0, 5fr)", styles_css)
        self.assertIn(".top-nav .nav-btn.is-active", styles_css)
        self.assertIn("translateY(1px)", styles_css)
        self.assertIn("prefers-reduced-motion", styles_css)

    def test_navigation_music_and_update_progress_refinements(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        index_html = (web_dir / "index.html").read_text(encoding="utf-8")
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
        self.assertIn('class="brand-area"', index_html)
        self.assertIn("从 GitHub 仓库下载最新文件，更新后需重启才能生效。注意，本地武将养成数据与已配置队伍数据不受影响。", app_js)
        self.assertIn("update-progress-caption", app_js)
        self.assertIn("下载中 ·", app_js)
        self.assertIn("更新中 ·", app_js)
        self.assertIn(".brand-area { display: flex; align-items: center; gap: 12px; }", styles_css)
        self.assertIn(".brand-area .music-entry { margin: 0; }", styles_css)
        self.assertIn(".music-toggle.is-playing", styles_css)
        self.assertIn("width: 110px;", styles_css)
        self.assertIn("text-align: center;", styles_css)
        self.assertIn("background: #0e0e0d;", styles_css)
        self.assertIn("background: #d3a55f;", styles_css)

    def test_unified_report_and_fixed_settings_controls(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
        self.assertIn("function renderRoundPager", app_js)
        self.assertIn('class="modal-panel result-panel is-unified-report"', app_js)
        self.assertIn('<h2>战报</h2>', app_js)
        self.assertIn('aria-label="上一回合"', app_js)
        self.assertIn('aria-label="下一回合"', app_js)
        self.assertIn("index <= 0 ? 'disabled' : ''", app_js)
        self.assertIn("index >= pages.length - 1 ? 'disabled' : ''", app_js)
        self.assertIn("function syncMobileBottomInset", app_js)
        self.assertIn("debug.sbBottom", app_js)
        self.assertIn("战报弹窗只能通过右上角", app_js)
        result_renderer = app_js.split("function renderResultModal", 1)[1].split(
            "function reportViewOptions", 1
        )[0]
        self.assertNotIn("result-teams", result_renderer)
        self.assertNotIn("result-tabs", result_renderer)
        self.assertNotIn("renderResultSummary", app_js)
        self.assertNotIn("返回布阵", result_renderer)
        self.assertNotIn("renderReportJumpBar", result_renderer)
        self.assertIn("position: fixed;", styles_css)
        self.assertIn("var(--mobile-nav-bottom", styles_css)
        self.assertIn("min-height: 0;", styles_css)
        self.assertIn("max-height: 100%;", styles_css)
        self.assertIn("overflow-y: auto;", styles_css)
        self.assertIn("touch-action: pan-y;", styles_css)
        self.assertIn("color: #ff9f2e;", styles_css)
        self.assertIn("background: transparent;", styles_css)

    def test_battle_count_and_report_view_contract(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        # 对战次数输入框与快捷菜单。
        self.assertIn('data-action="toggle-count-menu"', app_js)
        self.assertIn('data-action="pick-count"', app_js)
        self.assertIn("对战次数", app_js)
        self.assertIn("BATTLE_COUNT_PRESETS = [10, 20, 50, 100]", app_js)
        self.assertIn("对战次数必须是 1–10000 的整数。", app_js)
        # 多次对战进度文案与结果弹窗视图胶囊。
        self.assertIn('data-action="report-view"', app_js)
        self.assertIn("推演中 ", app_js)
        self.assertIn("function renderBattleStats", app_js)
        self.assertIn("function normalizeResultView", app_js)
        self.assertIn("平均统计", app_js)
        self.assertIn("终局统计", app_js)
        self.assertIn("终局详情", app_js)
        self.assertIn("stats-tally", app_js)
        self.assertIn("stats-portrait-name", app_js)
        # 队别类必须小写拼接（契约 is-team-a/is-team-b），防止回退成 is-team-A。
        self.assertIn('class="stats-side is-team-${', app_js)
        self.assertIn("toLowerCase()", app_js)
        self.assertNotIn('is-team-${team}"', app_js)
        # 布阵中间列：次数框就位、状态提示行移除。
        center_start = app_js.index("function renderCenter")
        center_end = app_js.index("function ", center_start + 1)
        center = app_js[center_start:center_end]
        self.assertIn("count-field", center)
        self.assertNotIn("center-status", center)
        self.assertNotIn("center-status", app_js)

    def test_tutorial_team_and_portrait_safety_contract(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
        self.assertIn("'team-actions'", app_js)
        self.assertIn("'team-config'", app_js)
        self.assertIn("一键上阵与一键下阵", app_js)
        self.assertIn("TUTORIAL_STEPS.length", app_js)
        self.assertIn("arena_tutorial_bubble_positions", app_js)
        self.assertIn("setPointerCapture", app_js)
        self.assertIn("function clearTutorialArtifacts", app_js)
        self.assertIn("function tutorialCloseTransientState", app_js)
        self.assertIn("function tutorialSavedPosition", app_js)
        self.assertIn("team-config-remove-general", app_js)
        self.assertIn("slots[existingIndex] = previous", app_js)
        self.assertIn("slots[modal.slot] = newTeamConfigSlot", app_js)
        self.assertIn("portrait-delete-confirm", app_js)
        self.assertIn("确认删除立绘", app_js)
        self.assertIn("stopPropagation", app_js)
        # v5.32：教程「关闭战报」步闩锁——先等到战报打开再等关闭，
        # check 不再是裸 !state.reportOpen（防提前跳步回退）。
        self.assertIn("tutorialReportSeen", app_js)
        self.assertIn("tutorialReportSeen && !state.reportOpen", app_js)
        self.assertIn(".tutorial-bubble.is-selected", styles_css)
        self.assertIn(".team-config-remove-general", styles_css)
        self.assertIn("left: -4px;", styles_css)
        self.assertIn("position: fixed;", styles_css)

    def test_team_scroll_and_detail_troops_contract(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
        web_data = (DATA_DIR.parent / "battle_arena" / "web_data.py").read_text(encoding="utf-8")
        self.assertIn("let teamConfigScrollTop = 0", app_js)
        self.assertIn("function captureTeamConfigScroll", app_js)
        self.assertIn("function restoreTeamConfigScroll", app_js)
        self.assertIn("captureTeamConfigScroll();", app_js)
        self.assertIn("restoreTeamConfigScroll();", app_js)
        self.assertIn("data-general-troops-range", app_js)
        self.assertIn("data-general-troops-number", app_js)
        self.assertIn("function setGeneralTroops", app_js)
        self.assertIn("troops: Number(general.troops || 1000)", app_js)
        self.assertIn("generalTroopsDirtyUid", app_js)
        detail_start = app_js.index("function renderDetailInfoTab")
        detail_end = app_js.index("function carriedSkillBoxes", detail_start)
        detail = app_js[detail_start:detail_end]
        self.assertNotIn("detail-meter-bar", detail)
        self.assertIn("detail-aptitude-heading", detail)
        self.assertIn("detail-troop-select", detail)
        self.assertIn(".detail-troops-editor", styles_css)
        self.assertIn(".detail-aptitude-divider", styles_css)
        self.assertIn("box-shadow: inset 1px 0 2px #000", styles_css)
        self.assertIn('request.get("troops"', web_data)
        self.assertIn('"troops": troops', web_data)

    def test_points_ime_skill_buttons_and_update_channels_contract(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
        self.assertIn("function captureDetailPointsScroll", app_js)
        self.assertIn("function restoreDetailPointsScroll", app_js)
        self.assertIn("panel.scrollLeft", app_js)
        self.assertIn("panel.scrollTop", app_js)
        self.assertIn("is-points-tab", app_js)
        self.assertIn("handleLibraryCompositionStart", app_js)
        self.assertIn("handleLibraryCompositionEnd", app_js)
        self.assertIn("handleLibraryCompositionFocusOut", app_js)
        self.assertIn("scheduleLibrarySearchRender", app_js)
        self.assertIn("data-action=\"remote-test\"", app_js)
        self.assertIn("测试远端仓库连通性", app_js)
        self.assertIn("function renderRemoteTestLine", app_js)
        self.assertIn("kind: 'update-channel'", app_js)
        self.assertIn("data-action=\"select-update-channel\"", app_js)
        self.assertIn("/api/update/channel", app_js)
        self.assertIn("arena_update_channel", app_js)
        self.assertIn("重新选择渠道", app_js)
        self.assertIn(".remote-test-row", styles_css)
        self.assertIn("repeat(2, minmax(0, 1fr))", styles_css)
        self.assertIn(".detail-tab-panel.is-points-tab .point-values", styles_css)
        self.assertIn(".library-head-actions:not(.is-general) > button", styles_css)
        self.assertIn("flex: 1 1 0", styles_css)
        self.assertIn("text-align: left", styles_css)

    def test_points_alignment_and_playlist_contract(self) -> None:
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")
        styles_css = (web_dir / "styles.css").read_text(encoding="utf-8")
        self.assertIn("playlists: []", app_js)
        self.assertIn("async function loadPlaylists", app_js)
        self.assertIn("async function playlistAction", app_js)
        self.assertIn("function renderPlaylistSection", app_js)
        self.assertIn("kind: 'playlist-create'", app_js)
        self.assertIn("kind: 'playlist-detail'", app_js)
        self.assertIn("kind: 'playlist-picker'", app_js)
        self.assertIn("kind: 'playlist-delete'", app_js)
        self.assertIn("function playPlaylist", app_js)
        self.assertIn("function rebuildMusicShuffle", app_js)
        self.assertIn("shuffleMusicNames", app_js)
        self.assertIn("state.music.mode === 'single'", app_js)
        self.assertIn("歌曲已存在", app_js)
        self.assertIn("data-playlist-edit-field", app_js)
        self.assertIn("playlist-remove-confirm", app_js)
        self.assertIn("playlist-pick-all", app_js)
        self.assertIn("loadMusicDuration", app_js)
        self.assertIn(".playlist-table-row", styles_css)
        self.assertIn(".playlist-song-row", styles_css)
        self.assertIn(".playlist-dropdown", styles_css)
        self.assertIn(".settings-section.playlist-section", styles_css)
        self.assertIn("overflow: visible", styles_css)
        points = styles_css[styles_css.index("/* 竖屏加点页"):]
        self.assertIn("flex: 1 1 auto", points)
        self.assertIn("margin-left: auto", points)
        self.assertIn("text-align: right", points)
        self.assertIn("justify-content: flex-end", points)

    def test_view_container_and_library_alignment_css(self) -> None:
        styles_css = (DATA_DIR.parent / "battle_arena" / "web" / "styles.css").read_text(
            encoding="utf-8"
        )
        self.assertIn("width: min(1540px, calc(100% - 48px));", styles_css)
        self.assertIn("margin: 0 auto;", styles_css)
        self.assertIn("padding: 20px 0 40px;", styles_css)
        self.assertIn("width: min(100% - 28px, 720px);", styles_css)
        self.assertIn("transform: translateY(36.8px);", styles_css)
        self.assertIn("width: 92px;", styles_css)
        self.assertIn("height: 32px;", styles_css)
        self.assertIn("min-height: 222.8px;", styles_css)
        self.assertIn("grid-template-rows: 108px auto auto;", styles_css)
        self.assertIn("transform: none;", styles_css)
        self.assertIn("width: calc((100% - 8px) / 3);", styles_css)
        self.assertIn("position: fixed;", styles_css)
        self.assertIn("overflow-y: auto;", styles_css)

    def test_build_config_uses_default_skills_and_active_bond(self) -> None:
        config, seed = build_battle_config(
            battle_request(), catalog=self.catalog
        )
        self.assertEqual(seed, 7)
        parsed = parse_config(config)
        self.assertEqual([len(team.generals) for team in parsed.teams], [2, 2])
        self.assertEqual([bond.bond_id for bond in parsed.bonds], ["自建双壁"])
        self.assertEqual(
            parsed.teams[0].generals[0].inherent_skill.skill_id,
            "my_command_guard",
        )
        self.assertEqual(
            [skill.skill_id for skill in parsed.teams[0].generals[0].carried_skills],
            ["test_troop_shield", "test_formation_shield"],
        )

    def test_explicit_carried_skill_uids_and_battle_run(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:my_control",
            "custom:my_dispel",
        ]
        # 同队同名战法（v4.55）：副将默认携带的清心与主将显式的清心同名，
        # 显式改掉副将携带以保持队伍合法。
        request["teams"][0]["generals"][1]["carried_skill_uids"] = [
            "custom:my_strip",
        ]
        config, _ = build_battle_config(request, catalog=self.catalog)
        parsed = parse_config(config)
        self.assertEqual(
            [skill.skill_id for skill in parsed.teams[0].generals[0].carried_skills],
            ["my_control", "my_dispel"],
        )
        result = run_web_battle(request, catalog=self.catalog)
        self.assertTrue(result["ok"])
        self.assertEqual(result["result"]["rounds_completed"], 2)
        self.assertIn(result["result"]["winner_team_id"], {"A", "B", None})
        unit_stats = result["result"]["stats"]["units"]
        self.assertTrue(all("skills" in unit for unit in unit_stats.values()))
        self.assertTrue(
            any(unit["normal_attacks"] > 0 for unit in unit_stats.values())
        )

    def test_build_config_passes_yellow_turban_label(self) -> None:
        # v5.35 黄巾军标签透传：张角（generals.json yellow_turban: true）
        # 经 build_battle_config 组进对战后，配置带 yellow_turban、
        # 战斗 metadata 的黄巾军集合含其 unit_id；非黄巾军为 False。
        from battle_arena import build_battle
        from battle_arena.unit_labels import YELLOW_TURBAN_KEY

        request = {
            "seed": 7,
            "max_rounds": 2,
            "teams": [
                {
                    "generals": [
                        {"uid": "zhang_jiao", "troops": 10000},
                        {"uid": "guan_yu", "troops": 10000},
                    ]
                },
                {
                    "generals": [
                        {"uid": "yuan_shu", "troops": 10000},
                    ]
                },
            ],
        }
        config, seed = build_battle_config(request, catalog=self.catalog)
        parsed = parse_config(config)
        zhang, guan = parsed.teams[0].generals[0], parsed.teams[0].generals[1]
        self.assertEqual(zhang.name, "张角")
        self.assertTrue(
            zhang.yellow_turban, "张角配置应带 yellow_turban 标签"
        )
        self.assertFalse(guan.yellow_turban, "关羽不应带黄巾军标签")
        battle = build_battle(parsed, seed=seed)
        turbans = battle.context.metadata[YELLOW_TURBAN_KEY]
        self.assertIn("A1", turbans, "黄巾军集合应含张角的 unit_id")
        self.assertNotIn("A2", turbans, "关羽不应在黄巾军集合")
        self.assertNotIn("B1", turbans, "袁术不应在黄巾军集合")

    def test_duplicate_skill_and_unknown_general_are_rejected(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:my_command_guard"
        ]
        with self.assertRaisesRegex(ConfigError, "重复装备战法"):
            build_battle_config(request, catalog=self.catalog)

        request = battle_request()
        request["teams"][0]["generals"][0]["uid"] = "missing"
        with self.assertRaisesRegex(ConfigError, "未知武将"):
            build_battle_config(request, catalog=self.catalog)

    def test_inherent_skill_cannot_be_carried(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:my_final_strike"
        ]
        with self.assertRaisesRegex(ConfigError, "不能携带武将的自带战法"):
            build_battle_config(request, catalog=self.catalog)

        # 默认携带数据同样受限：修正后的试炼·游骑副将只保留合法携带战法。
        request = battle_request()
        request["teams"][0]["generals"][1]["uid"] = (
            "custom_team_library__team1_2"
        )
        config, _ = build_battle_config(request, catalog=self.catalog)
        parsed = parse_config(config)
        self.assertEqual(
            [skill.skill_id for skill in parsed.teams[0].generals[1].carried_skills],
            ["my_active_heal"],
        )

    def test_empty_team_and_command_cost_are_rejected(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"] = []
        with self.assertRaisesRegex(ConfigError, "1-3"):
            build_battle_config(request, catalog=self.catalog)

        request = battle_request()
        request["max_command_cost"] = 10
        request["teams"][0]["generals"] = [
            {"uid": "my_shield_commander"},
            {"uid": "my_shield_deputy"},
            {"uid": "my_spear_deputy"},
        ]
        with self.assertRaisesRegex(ConfigError, "御值合计"):
            build_battle_config(request, catalog=self.catalog)

    def test_unknown_skill_uid_is_rejected(self) -> None:
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "unknown:20066"
        ]
        with self.assertRaisesRegex(ConfigError, "未知战法"):
            build_battle_config(request, catalog=self.catalog)

    def test_portrait_import_and_listing(self) -> None:
        # 1x1 白色 PNG（最小合法图片）。
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            catalog = build_catalog(data_dir)

            saved = save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "原皮",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            self.assertEqual(saved["saved"], "SP马超.png")
            kinds = {item["kind"] for item in saved["portraits"]}
            self.assertEqual(kinds, {"原皮"})
            self.assertEqual(saved["general"]["image"], "/api/portrait?file=SP马超.png")

            save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "典藏",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "皮肤",
                    "skin_name": "赤兔",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            listing = list_portraits("sp_ma_chao", catalog=catalog)
            self.assertEqual(len(listing["portraits"]), 3)
            self.assertEqual(
                [item["kind"] for item in listing["portraits"]],
                ["原皮", "典藏", "皮肤"],
            )

            data, content_type = load_portrait_file(
                "SP马超.png", data_dir=data_dir
            )
            self.assertTrue(data.startswith(b"\x89PNG"))
            self.assertEqual(content_type, "image/png")

            with self.assertRaisesRegex(ConfigError, "非法的立绘文件名"):
                load_portrait_file("../generals.json", data_dir=data_dir)

    def test_portrait_skin_name_is_required_and_sanitized(self) -> None:
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            catalog = build_catalog(data_dir)

            with self.assertRaisesRegex(ConfigError, "皮肤名称"):
                save_portrait(
                    {
                        "uid": "sp_ma_chao",
                        "kind": "皮肤",
                        "data_base64": png_base64,
                    },
                    catalog=catalog,
                )

            saved = save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "皮肤",
                    "skin_name": 'a/b\\c:"d',
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )
            # 每个非法字符各替换为一个下划线（: 与 " 相邻 → 两个下划线）。
            self.assertEqual(saved["saved"], "SP马超-a_b_c__d.png")

            with self.assertRaisesRegex(ConfigError, "只支持 PNG"):
                save_portrait(
                    {
                        "uid": "sp_ma_chao",
                        "kind": "原皮",
                        "data_base64": "bm90LWFuLWltYWdl",
                    },
                    catalog=catalog,
                )


    def test_portrait_delete_updates_listing_and_image(self) -> None:
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            # 干净克隆没有 general_data.json（本机文件不进 git）：补一个
            # 最小空文档，再由下方构造确定起点。
            data_path = data_dir / "general_data.json"
            if not data_path.exists():
                data_path.write_text(
                    json.dumps(
                        {"schema_version": 1, "general_data": {}},
                        ensure_ascii=False, indent=2,
                    ) + "\n",
                    encoding="utf-8",
                )
            # v5.41：image 为空时展示由本机典藏标记推导——固定起点为未
            # 点亮典藏，避免断言依赖本机 data 的典藏/动态状态。条目缺失
            # （干净克隆副本）按新武将兜底形状起底。
            document = json.loads(data_path.read_text(encoding="utf-8"))
            entry = document["general_data"].setdefault(
                "sp_ma_chao", default_battle_state()
            )
            entry["collection_skin"] = False
            entry["dynamic_skin"] = False
            entry.pop("image", None)
            (data_dir / "general_data.json").write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            catalog = build_catalog(data_dir)
            save_portrait(
                {"uid": "sp_ma_chao", "kind": "原皮", "data_base64": png_base64},
                catalog=catalog,
            )
            save_portrait(
                {"uid": "sp_ma_chao", "kind": "典藏", "data_base64": png_base64},
                catalog=catalog,
            )
            save_portrait(
                {
                    "uid": "sp_ma_chao",
                    "kind": "皮肤",
                    "skin_name": "赤兔",
                    "data_base64": png_base64,
                },
                catalog=catalog,
            )

            # 移除皮肤：列表减少，武将 image 不受影响。
            removed = delete_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超-赤兔.png"},
                catalog=catalog,
            )
            self.assertEqual(removed["deleted"], "SP马超-赤兔.png")
            self.assertEqual(
                [item["file"] for item in removed["portraits"]],
                ["SP马超.png", "SP马超-典藏.png"],
            )
            # 非原皮移除时 general 保持 list_portraits 的武将名字符串。
            self.assertEqual(removed["general"], "SP马超")

            # 移除原皮：image 字段被清空（无其它原皮文件可指）。
            removed = delete_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超.png"},
                catalog=catalog,
            )
            self.assertEqual(removed["deleted"], "SP马超.png")
            self.assertEqual(
                [item["kind"] for item in removed["portraits"]], ["典藏"]
            )
            self.assertIsNone(removed["general"]["image"])

            refreshed = build_catalog(data_dir)
            self.assertIsNone(
                refreshed.generals_by_uid["sp_ma_chao"].get("image")
            )

            with self.assertRaisesRegex(ConfigError, "立绘不存在"):
                delete_portrait(
                    {"uid": "sp_ma_chao", "file": "SP马超.png"},
                    catalog=catalog,
                )
            with self.assertRaisesRegex(ConfigError, "非法的立绘文件名"):
                delete_portrait(
                    {"uid": "sp_ma_chao", "file": "../generals.json"},
                    catalog=catalog,
                )
            # 先放一个不属于该武将的立绘文件，再验证归属校验。
            (data_dir / "立绘" / "别人-典藏.png").write_bytes(b"\x89PNG\r\n\x1a\n")
            with self.assertRaisesRegex(ConfigError, "不属于该武将"):
                delete_portrait(
                    {"uid": "sp_ma_chao", "file": "别人-典藏.png"},
                    catalog=catalog,
                )
            with self.assertRaisesRegex(ConfigError, "未知武将"):
                delete_portrait(
                    {"uid": "nobody", "file": "SP马超-典藏.png"},
                    catalog=catalog,
                )

    def test_portrait_delete_falls_back_to_other_original_image(self) -> None:
        png_base64 = (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
            "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
        )
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            shutil.copytree(DATA_DIR, data_dir, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("立绘"))
            catalog = build_catalog(data_dir)
            save_portrait(
                {"uid": "sp_ma_chao", "kind": "原皮", "data_base64": png_base64},
                catalog=catalog,
            )
            # 直接放入另一扩展名的原皮文件（不走 save_portrait 的覆盖逻辑）。
            (data_dir / "立绘" / "SP马超.jpg").write_bytes(b"\xff\xd8\xffextra")

            removed = delete_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超.png"},
                catalog=catalog,
            )
            self.assertEqual(removed["deleted"], "SP马超.png")
            self.assertEqual(
                removed["general"]["image"], "/api/portrait?file=SP马超.jpg"
            )
            self.assertEqual(
                [item["file"] for item in removed["portraits"]],
                ["SP马超.jpg"],
            )
        general = self.catalog.generals_by_uid["my_shield_commander"]
        level_one = attributes_at_level(general, 1)
        level_ten = attributes_at_level(general, 10)
        self.assertEqual(level_one["attack"], 112.2)
        self.assertEqual(level_ten["attack"], 132.0)
        self.assertIsNotNone(level_one["charisma"])
        self.assertIsNotNone(level_one["politics"])
        self.assertGreater(level_ten["charisma"], level_one["charisma"])
        self.assertGreater(level_ten["politics"], level_one["politics"])

        request = battle_request()
        request["teams"][0]["generals"][0]["level"] = 10
        config, _ = build_battle_config(request, catalog=self.catalog)
        parsed = parse_config(config)
        general_config = parsed.teams[0].generals[0]
        self.assertEqual(general_config.level, 10)
        self.assertEqual(general_config.attack, 132.0)
        self.assertEqual(general_config.defense, 102.0)

    def test_max_troops_is_10000(self) -> None:
        self.assertEqual(self.catalog.meta["max_troops"], 10000)
        for troops in (1, 1234, 10000):
            with self.subTest(troops=troops):
                request = battle_request()
                request["teams"][0]["generals"][0]["troops"] = troops
                config, _ = build_battle_config(request, catalog=self.catalog)
                parsed = parse_config(config)
                self.assertEqual(parsed.teams[0].generals[0].troops, troops)

        request = battle_request()
        request["teams"][0]["generals"][0]["troops"] = 10001
        with self.assertRaisesRegex(ConfigError, "不能大于 10000"):
            build_battle_config(request, catalog=self.catalog)

    def test_update_general_persists_to_data_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            new_catalog, updated = update_general(
                {
                    "uid": "my_shield_commander",
                    "base_attributes": {
                        "attack": 100,
                        "defense": 80,
                        "speed": 60,
                        "intelligence": 70,
                        "charisma": 90,
                        "politics": 85,
                    },
                    "growth": {
                        "attack": 2.0,
                        "defense": 1.5,
                        "speed": 1.0,
                        "intelligence": 1.2,
                        "charisma": 0.9,
                        "politics": 0.8,
                    },
                    "aptitudes": {
                        "SHIELD": "S",
                        "CAVALRY": "A",
                        "SPEAR": "B",
                        "BOW": "C",
                        "SIEGE": "C",
                    },
                    "faction": "测试阵营",
                },
                catalog=catalog,
            )
            self.assertEqual(updated["base_attributes"]["attack"], 100.0)
            self.assertEqual(updated["growth"]["attack"], 2.0)
            self.assertEqual(updated["faction"], "测试阵营")
            self.assertEqual(updated["attack"], 198.0)
            self.assertEqual(
                new_catalog.generals_by_uid["my_shield_commander"]["attack"],
                198.0,
            )

            saved = json.loads(
                (data_dir / "test_generals.json").read_text(encoding="utf-8")
            )
            entry = saved["general_library"]["my_shield_commander"]
            self.assertEqual(entry["base_attributes"]["intelligence"], 70.0)
            self.assertEqual(entry["base_attributes"]["charisma"], 90.0)
            self.assertEqual(entry["growth"]["politics"], 0.8)
            self.assertEqual(entry["growth"]["speed"], 1.0)
            self.assertEqual(entry["faction"], "测试阵营")


    def test_update_general_config_persists_progression(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            catalog, reset = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            self.assertEqual(reset["level"], 1)
            self.assertEqual(reset["advancement"], 0)
            self.assertEqual(reset["free_points_total"], 0)
            catalog, updated = update_general_config(
                {
                    "uid": "sp_ma_chao",
                    "level": 10,
                    "advancement": 1,
                    "allocated_attributes": {"attack": 20},
                },
                catalog=catalog,
            )
            self.assertEqual(updated["level"], 10)
            self.assertEqual(updated["advancement"], 1)
            self.assertEqual(updated["free_points_total"], 20)
            self.assertEqual(updated["available_free_points"], 0)
            self.assertEqual(updated["total_attributes"]["attack"], 160.7)
            self.assertIs(
                catalog.generals_by_uid["sp_ma_chao"],
                updated,
            )

            # v4.98 分离：对战状态落本地 general_data.json（config 只存元数据）
            saved = json.loads(
                (data_dir / "general_data.json").read_text(encoding="utf-8")
            )
            entry = saved["general_data"]["sp_ma_chao"]
            self.assertEqual(entry["level"], 10)
            self.assertEqual(entry["advancement"], 1)
            self.assertEqual(entry["allocated_attributes"]["attack"], 20)

    def test_update_general_config_reset_clears_progression(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            catalog, progressed = update_general_config(
                {
                    "uid": "sp_ma_chao",
                    "level": 10,
                    "advancement": 1,
                    "allocated_attributes": {"intelligence": 20},
                },
                catalog=catalog,
            )
            self.assertEqual(progressed["free_points_spent"], 20)

            catalog, reset = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            self.assertEqual(reset["level"], 1)
            self.assertEqual(reset["advancement"], 0)
            self.assertEqual(reset["free_points_total"], 0)
            self.assertEqual(reset["free_points_spent"], 0)
            self.assertEqual(reset["available_free_points"], 0)
            self.assertEqual(
                reset["allocated_attributes"],
                {key: 0 for key in reset["allocated_attributes"]},
            )
            self.assertEqual(reset["total_attributes"]["intelligence"], 37.1)

    def test_update_general_config_rejects_decreases(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            # 先重置到确定起点再升到已知等级，避免依赖正式数据的当前状态。
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "level": 50},
                catalog=catalog,
            )
            with self.assertRaisesRegex(ConfigError, "等级只能增加"):
                update_general_config(
                    {"uid": "sp_ma_chao", "level": 49},
                    catalog=catalog,
                )
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "level": 10, "advancement": 2},
                catalog=catalog,
            )
            with self.assertRaisesRegex(ConfigError, "等级只能增加"):
                update_general_config(
                    {"uid": "sp_ma_chao", "level": 9},
                    catalog=catalog,
                )
            with self.assertRaisesRegex(ConfigError, "进阶数只能增加"):
                update_general_config(
                    {"uid": "sp_ma_chao", "advancement": 1},
                    catalog=catalog,
                )

    def test_update_general_config_rejects_over_allocation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            catalog, _ = update_general_config(
                {"uid": "sp_ma_chao", "reset": True},
                catalog=catalog,
            )
            with self.assertRaisesRegex(ConfigError, "超过当前可用上限"):
                update_general_config(
                    {
                        "uid": "sp_ma_chao",
                        "level": 10,
                        "advancement": 0,
                        "allocated_attributes": {"attack": 11},
                    },
                    catalog=catalog,
                )


class SkinFlagTests(unittest.TestCase):
    """典藏/动态皮肤参数：存储、自由点 +10、立绘切换联动。"""

    def _temp_catalog(self) -> tuple[Path, Any]:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        data_dir = Path(temp_dir.name) / "data"
        shutil.copytree(DATA_DIR, data_dir)
        catalog = build_catalog(data_dir)
        # 统一重置到确定起点（1 级、零进阶、无皮肤标记、原皮立绘），
        # 避免测试结果依赖正式数据文件的当前状态。
        catalog, _ = update_general_config(
            {"uid": "sp_ma_chao", "reset": True},
            catalog=catalog,
        )
        return data_dir, catalog

    def test_skin_flags_persist_and_add_free_points(self) -> None:
        data_dir, catalog = self._temp_catalog()
        catalog, _ = update_general_config(
            {"uid": "sp_ma_chao", "reset": True},
            catalog=catalog,
        )
        catalog, updated = update_general_config(
            {
                "uid": "sp_ma_chao",
                "level": 10,
                "collection_skin": True,
                "dynamic_skin": True,
            },
            catalog=catalog,
        )
        self.assertTrue(updated["collection_skin"])
        self.assertTrue(updated["dynamic_skin"])
        # 10 级 10 点 + 进阶 0 + 典藏 10 + 动态 10 = 30
        self.assertEqual(updated["free_points_total"], 30)
        self.assertEqual(updated["available_free_points"], 30)
        saved = json.loads(
            (data_dir / "general_data.json").read_text(encoding="utf-8")
        )
        entry = saved["general_data"]["sp_ma_chao"]
        self.assertTrue(entry["collection_skin"])
        self.assertTrue(entry["dynamic_skin"])

        catalog, reset = update_general_config(
            {"uid": "sp_ma_chao", "reset": True},
            catalog=catalog,
        )
        self.assertFalse(reset["collection_skin"])
        self.assertFalse(reset["dynamic_skin"])
        self.assertEqual(reset["free_points_total"], 0)
        # 重置后立绘切回原皮（SP马超.png 存在）。
        self.assertEqual(
            reset["image"], "/api/portrait?file=SP马超.png"
        )

    def test_skin_points_cover_allocation_and_reset_reclaims(self) -> None:
        data_dir, catalog = self._temp_catalog()
        catalog, _ = update_general_config(
            {"uid": "sp_ma_chao", "reset": True},
            catalog=catalog,
        )
        catalog, updated = update_general_config(
            {
                "uid": "sp_ma_chao",
                "collection_skin": True,
                "allocated_attributes": {"attack": 10},
            },
            catalog=catalog,
        )
        # 1 级 0 点 + 典藏 10 点 = 10；分配 10 点后剩余 0。
        self.assertEqual(updated["free_points_total"], 10)
        self.assertEqual(updated["available_free_points"], 0)
        with self.assertRaisesRegex(ConfigError, "超过当前可用上限"):
            update_general_config(
                {
                    "uid": "sp_ma_chao",
                    "allocated_attributes": {"attack": 11},
                },
                catalog=catalog,
            )

    def test_battle_config_carries_skin_flags(self) -> None:
        _, catalog = self._temp_catalog()
        catalog, _ = update_general_config(
            {"uid": "sp_ma_chao", "collection_skin": True},
            catalog=catalog,
        )
        request = battle_request()
        request["teams"] = [
            {"generals": [{"uid": "sp_ma_chao", "troops": 3000}]},
            {
                "generals": [
                    {"uid": "trial_cavalry_commander", "troops": 3000}
                ]
            },
        ]
        config, _ = build_battle_config(request, catalog=catalog)
        first = config["teams"][0]["generals"][0]
        second = config["teams"][1]["generals"][0]
        self.assertTrue(first["collection_skin"])
        self.assertFalse(first["dynamic_skin"])
        self.assertFalse(second["collection_skin"])
        self.assertFalse(second["dynamic_skin"])
        parse_config(config)

    def test_select_portrait_links_collection_and_blocks_original(
        self,
    ) -> None:
        data_dir, catalog = self._temp_catalog()
        skin_file = data_dir / "立绘" / "SP马超-测试皮肤.png"
        skin_file.write_bytes(b"fake")

        result = select_portrait(
            {"uid": "sp_ma_chao", "file": "SP马超-典藏.png"},
            catalog=catalog,
        )
        self.assertEqual(result["kind"], "典藏")
        self.assertEqual(
            result["general"]["image"],
            "/api/portrait?file=SP马超-典藏.png",
        )
        self.assertTrue(result["general"]["collection_skin"])

        result = select_portrait(
            {"uid": "sp_ma_chao", "file": "SP马超-测试皮肤.png"},
            catalog=catalog,
        )
        self.assertEqual(result["kind"], "皮肤")
        # 切换为普通皮肤不改变典藏/动态参数。
        self.assertTrue(result["general"]["collection_skin"])
        self.assertFalse(result["general"]["dynamic_skin"])

        with self.assertRaisesRegex(ConfigError, "不能切换回原皮"):
            select_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超.png"},
                catalog=catalog,
            )
        saved = json.loads(
            (data_dir / "general_data.json").read_text(encoding="utf-8")
        )
        entry = saved["general_data"]["sp_ma_chao"]
        self.assertTrue(entry["collection_skin"])
        self.assertFalse(entry["dynamic_skin"])

    def test_select_portrait_allows_original_when_flags_off(self) -> None:
        _, catalog = self._temp_catalog()
        result = select_portrait(
            {"uid": "sp_ma_chao", "file": "SP马超.png"},
            catalog=catalog,
        )
        self.assertEqual(result["kind"], "原皮")
        self.assertEqual(
            result["general"]["image"], "/api/portrait?file=SP马超.png"
        )
        self.assertFalse(result["general"]["collection_skin"])
        self.assertFalse(result["general"]["dynamic_skin"])

    def test_select_portrait_rejects_foreign_and_missing_files(self) -> None:
        _, catalog = self._temp_catalog()
        with self.assertRaisesRegex(ConfigError, "不属于该武将"):
            select_portrait(
                {"uid": "sp_ma_chao", "file": "周瑜.png"},
                catalog=catalog,
            )
        with self.assertRaisesRegex(ConfigError, "立绘不存在"):
            select_portrait(
                {"uid": "sp_ma_chao", "file": "SP马超-不存在.png"},
                catalog=catalog,
            )

    def test_set_skin_flag_collection_prefers_collection_portrait(
        self,
    ) -> None:
        _, catalog = self._temp_catalog()
        result = set_skin_flag(
            {"uid": "sp_ma_chao", "flag": "collection"}, catalog=catalog
        )
        self.assertTrue(result["changed"])
        self.assertTrue(result["general"]["collection_skin"])
        self.assertEqual(
            result["general"]["image"],
            "/api/portrait?file=SP马超-典藏.png",
        )
        # 单向开关：重复激活保持原状。
        again = set_skin_flag(
            {"uid": "sp_ma_chao", "flag": "collection"}, catalog=catalog
        )
        self.assertFalse(again["changed"])

    def test_set_skin_flag_dynamic_keeps_portrait(self) -> None:
        _, catalog = self._temp_catalog()
        result = set_skin_flag(
            {"uid": "sp_ma_chao", "flag": "dynamic"}, catalog=catalog
        )
        self.assertTrue(result["general"]["dynamic_skin"])
        self.assertFalse(result["general"]["collection_skin"])
        # 「动」不切换立绘。
        self.assertEqual(
            result["general"]["image"], "/api/portrait?file=SP马超.png"
        )

    def test_set_skin_flag_collection_falls_back_by_rules(self) -> None:
        # 无典藏立绘的武将：动态点亮后按「典」不切回原皮，立绘保持不变。
        # 预夹具不依赖正式数据的立绘状态——移除 xu_you 的典藏（如有）。
        data_dir, catalog = self._temp_catalog()
        portrait_dir = data_dir / "立绘"
        for path in portrait_dir.glob("许攸-典藏.*"):
            path.unlink()
        original_image = catalog.generals_by_uid["xu_you"]["image"]
        result = set_skin_flag(
            {"uid": "xu_you", "flag": "dynamic"}, catalog=catalog
        )
        self.assertTrue(result["general"]["dynamic_skin"])
        self.assertEqual(result["general"]["image"], original_image)
        result = set_skin_flag(
            {"uid": "xu_you", "flag": "collection"}, catalog=catalog
        )
        self.assertTrue(result["general"]["collection_skin"])
        self.assertEqual(result["general"]["image"], original_image)

    def test_set_skin_flag_rejects_unknown_flag(self) -> None:
        _, catalog = self._temp_catalog()
        with self.assertRaisesRegex(ConfigError, "flag"):
            set_skin_flag(
                {"uid": "sp_ma_chao", "flag": "other"}, catalog=catalog
            )


class ImageMigrationTests(unittest.TestCase):
    """v5.41：展示立绘地址 image 迁到本地 general_data.json。

    - 写操作（导入原皮 / 切换立绘 / 点亮典藏 / 重置）只动 data，随库
      general_config.json 字节不变（在线更新覆盖 config 不再丢立绘）；
    - data 与 config 都无 image 时按本机典藏标记与立绘文件推导默认展示
      （只读不落盘）；
    - 随库 config 残留的旧 image 键读侧忽略、不回落。
    """

    _PNG_BASE64 = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
        "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
    )

    def _temp_data(self) -> Path:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        data_dir = Path(temp_dir.name) / "data"
        shutil.copytree(DATA_DIR, data_dir)
        # 干净克隆没有 general_data.json（本机文件不进 git）：补一个最小
        # 空文档，用例各自的构造与断言不依赖本机文件是否存在。
        data_path = data_dir / "general_data.json"
        if not data_path.exists():
            data_path.write_text(
                json.dumps(
                    {"schema_version": 1, "general_data": {}},
                    ensure_ascii=False, indent=2,
                ) + "\n",
                encoding="utf-8",
            )
        return data_dir

    def test_write_ops_touch_data_and_leave_config_untouched(self) -> None:
        data_dir = self._temp_data()
        config_path = data_dir / "general_config.json"
        data_path = data_dir / "general_data.json"
        config_before = config_path.read_bytes()
        catalog = build_catalog(data_dir)
        self.assertEqual(config_path.read_bytes(), config_before)
        data_before = data_path.read_bytes()

        # 1) 导入原皮：image 写进 data。
        saved = save_portrait(
            {
                "uid": "sp_ma_chao",
                "kind": "原皮",
                "data_base64": self._PNG_BASE64,
            },
            catalog=catalog,
        )
        self.assertEqual(saved["saved"], "SP马超.png")
        self.assertEqual(
            saved["general"]["image"], "/api/portrait?file=SP马超.png"
        )
        self.assertNotEqual(data_path.read_bytes(), data_before)
        self.assertEqual(config_path.read_bytes(), config_before)
        data_before = data_path.read_bytes()

        # 2) 切换立绘为典藏：image 与 collection_skin 都写进 data。
        result = select_portrait(
            {"uid": "sp_ma_chao", "file": "SP马超-典藏.png"},
            catalog=catalog,
        )
        self.assertEqual(
            result["general"]["image"], "/api/portrait?file=SP马超-典藏.png"
        )
        self.assertTrue(result["general"]["collection_skin"])
        self.assertNotEqual(data_path.read_bytes(), data_before)
        self.assertEqual(config_path.read_bytes(), config_before)
        data_before = data_path.read_bytes()

        # 3) 重置：熄灭典藏、立绘切回原皮，仍只写 data。写操作后旧
        # catalog 已过期（干净克隆副本上其 image 是推导值、data 里是
        # 落盘值，两者可能分叉），重建后再重置。
        catalog = build_catalog(data_dir)
        _, reset = update_general_config(
            {"uid": "sp_ma_chao", "reset": True}, catalog=catalog
        )
        self.assertFalse(reset["collection_skin"])
        self.assertEqual(reset["image"], "/api/portrait?file=SP马超.png")
        self.assertNotEqual(data_path.read_bytes(), data_before)
        self.assertEqual(config_path.read_bytes(), config_before)

    def test_derived_default_image_when_data_has_none(self) -> None:
        data_dir = self._temp_data()
        config_path = data_dir / "general_config.json"
        data_path = data_dir / "general_data.json"

        def _strip_image() -> None:
            document = json.loads(data_path.read_text(encoding="utf-8"))
            # 条目缺失（干净克隆副本）按新武将兜底形状起底，再构造
            # 「data 无 image」的起点。
            entry = document["general_data"].setdefault(
                "sp_ma_chao", default_battle_state()
            )
            entry.pop("image", None)
            # 固定起点：未点亮典藏（本机 data 的典藏/动态可能已点亮，
            # 推导结果会随点亮状态变化）。
            entry["collection_skin"] = False
            data_path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        _strip_image()
        config_before = config_path.read_bytes()

        # 未点亮典藏 → 推导原皮立绘。
        catalog = build_catalog(data_dir)
        self.assertEqual(
            catalog.generals_by_uid["sp_ma_chao"]["image"],
            "/api/portrait?file=SP马超.png",
        )
        self.assertEqual(config_path.read_bytes(), config_before)

        # data 点亮典藏（有典藏立绘文件）→ 推导典藏立绘。
        document = json.loads(data_path.read_text(encoding="utf-8"))
        document["general_data"]["sp_ma_chao"]["collection_skin"] = True
        data_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        data_before = data_path.read_bytes()
        catalog = build_catalog(data_dir)
        self.assertEqual(
            catalog.generals_by_uid["sp_ma_chao"]["image"],
            "/api/portrait?file=SP马超-典藏.png",
        )

        # 无立绘文件（目录缺失）→ 降级 None，不抛异常。
        shutil.rmtree(data_dir / "立绘")
        catalog = build_catalog(data_dir)
        self.assertIsNone(catalog.generals_by_uid["sp_ma_chao"]["image"])

        # 推导只读：两次 build 均未改动任何数据文件。
        self.assertEqual(config_path.read_bytes(), config_before)
        self.assertEqual(data_path.read_bytes(), data_before)

    def test_config_leftover_image_key_is_ignored(self) -> None:
        data_dir = self._temp_data()
        config_path = data_dir / "general_config.json"
        data_path = data_dir / "general_data.json"
        # 模拟未迁移旧文件：config 条目残留 image，data 无 image。
        config_document = json.loads(
            config_path.read_text(encoding="utf-8")
        )
        config_document["general_configs"]["sp_ma_chao"]["image"] = (
            "/api/portrait?file=残留.png"
        )
        config_path.write_text(
            json.dumps(config_document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        data_document = json.loads(data_path.read_text(encoding="utf-8"))
        # 条目缺失（干净克隆副本）按新武将兜底形状起底。
        data_entry = data_document["general_data"].setdefault(
            "sp_ma_chao", default_battle_state()
        )
        data_entry.pop("image", None)
        # 固定起点：未点亮典藏（否则推导典藏立绘，见推导默认用例）。
        data_entry["collection_skin"] = False
        data_path.write_text(
            json.dumps(data_document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        # 读层：随库残留键被丢弃（合并条目无 image 键，缺省即空）。
        raw = load_general_configs(data_dir)["sp_ma_chao"]
        self.assertIsNone(raw.get("image"))

        # 展示层：典藏未点亮 → 推导原皮，绝不是 config 残留值。
        catalog = build_catalog(data_dir)
        image = catalog.generals_by_uid["sp_ma_chao"]["image"]
        self.assertEqual(image, "/api/portrait?file=SP马超.png")
        self.assertNotEqual(image, "/api/portrait?file=残留.png")

        # 再写一次配置也不把残留键带回 config（展示值已由推导兜底时
        # 重置不落盘，data 侧无论有无 image 键都不是 config 残留值）。
        _, updated = update_general_config(
            {"uid": "sp_ma_chao", "reset": True}, catalog=catalog
        )
        self.assertEqual(updated["image"], "/api/portrait?file=SP马超.png")
        meta_entry = json.loads(config_path.read_text(encoding="utf-8"))[
            "general_configs"
        ]["sp_ma_chao"]
        self.assertNotIn("image", meta_entry)
        data_entry = json.loads(data_path.read_text(encoding="utf-8"))[
            "general_data"
        ]["sp_ma_chao"]
        self.assertNotEqual(
            data_entry.get("image"), "/api/portrait?file=残留.png"
        )


class TroopTreasureTests(unittest.TestCase):
    """兵种宝物：装备/替换/卸下、适性提升一级（上限 S）与持久化（v4.54）。"""

    def _temp_catalog(self) -> tuple[Path, Any]:
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        data_dir = Path(temp_dir.name) / "data"
        shutil.copytree(DATA_DIR, data_dir)
        # 宝物测试对真实数据状态敏感（用户可能已在网页端装备宝物）：
        # 清空副本里的宝物字段，得到确定起点（不动真实数据）。
        # v4.98 分离：宝物是对战状态，存 general_data.json（config 只剩
        # 元数据）；旧单文件格式兼容起见两处都清。
        for filename, key in (
            ("general_config.json", "general_configs"),
            ("general_data.json", "general_data"),
        ):
            path = data_dir / filename
            document = json.loads(path.read_text(encoding="utf-8"))
            for entry in (document.get(key) or {}).values():
                if isinstance(entry, dict):
                    entry["troop_treasure"] = None
                    entry["troop_treasure_slot"] = None
            path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return data_dir, build_catalog(data_dir)

    def test_treasure_boosts_aptitude_one_grade_and_persists(self) -> None:
        # 甘宁骑 A → S；生效值进 merged 视图，基础值保留 base_aptitudes。
        data_dir, catalog = self._temp_catalog()
        catalog, result = set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        self.assertTrue(result["changed"])
        self.assertEqual((result["from"], result["to"]), ("A", "S"))
        updated = result["generals"][0]
        self.assertEqual(updated["aptitudes"]["CAVALRY"], "S")
        self.assertEqual(updated["base_aptitudes"]["CAVALRY"], "A")
        self.assertEqual(updated["troop_treasure"], "CAVALRY")
        self.assertEqual(updated["troop_treasure_slot"], 0)
        saved = json.loads(
            (data_dir / "general_data.json").read_text(encoding="utf-8")
        )
        entry = saved["general_data"]["gan_ning"]
        self.assertEqual(entry["troop_treasure"], "CAVALRY")
        self.assertEqual(entry["troop_treasure_slot"], 0)
        # 重读目录（等效服务重启后）仍生效。
        reread = build_catalog(data_dir)
        self.assertEqual(
            reread.generals_by_uid["gan_ning"]["aptitudes"]["CAVALRY"], "S"
        )

    def test_treasure_promotion_ladder_b_and_c(self) -> None:
        # SP关羽弓 C → B；再测 B → A（SP关羽盾 A？盾为 A 用弓 C 与骑下 B：
        # 找一名盾 B 武将）。
        _, catalog = self._temp_catalog()
        catalog, result = set_troop_treasure(
            {"uid": "sp_guan_yu", "troop_type": "BOW", "slot": 0},
            catalog=catalog,
        )
        self.assertEqual((result["from"], result["to"]), ("C", "B"))
        shield_b = next(
            uid
            for uid, general in catalog.generals_by_uid.items()
            if (general.get("base_aptitudes") or {}).get("SHIELD") == "B"
            and not general.get("troop_treasure")
        )
        catalog, result = set_troop_treasure(
            {"uid": shield_b, "troop_type": "SHIELD", "slot": 1},
            catalog=catalog,
        )
        self.assertEqual((result["from"], result["to"]), ("B", "A"))

    def test_treasure_rejects_s_grade_already_equipped_and_missing(self) -> None:
        _, catalog = self._temp_catalog()
        # 适性为 S（逐字文案，2026-11-27 用户确认）。
        with self.assertRaisesRegex(ConfigError, "该武将骑兵适性为S，无法提升"):
            set_troop_treasure(
                {"uid": "sp_guan_yu", "troop_type": "CAVALRY", "slot": 0},
                catalog=catalog,
            )
        # 已装备其它宝物后再装备 → 拒绝。
        catalog, _ = set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        with self.assertRaisesRegex(ConfigError, "该武将已装备兵种宝物"):
            set_troop_treasure(
                {"uid": "gan_ning", "troop_type": "BOW", "slot": 1},
                catalog=catalog,
            )
        # 没有该兵种适性（测试库中确有武将缺适性数据）。
        missing = next(
            uid
            for uid, general in catalog.generals_by_uid.items()
            if not (general.get("base_aptitudes") or {}).get("CAVALRY")
        )
        with self.assertRaisesRegex(ConfigError, "该武将没有骑兵适性，无法提升"):
            set_troop_treasure(
                {"uid": missing, "troop_type": "CAVALRY", "slot": 1},
                catalog=catalog,
            )

    def test_treasure_rejects_siege_and_bad_slot(self) -> None:
        _, catalog = self._temp_catalog()
        with self.assertRaisesRegex(ConfigError, "骑、盾、弓、枪"):
            set_troop_treasure(
                {"uid": "gan_ning", "troop_type": "SIEGE", "slot": 0},
                catalog=catalog,
            )
        for bad_slot in (2, -1, "x", None, True):
            with self.assertRaisesRegex(ConfigError, "slot"):
                set_troop_treasure(
                    {
                        "uid": "gan_ning",
                        "troop_type": "CAVALRY",
                        "slot": bad_slot,
                    },
                    catalog=catalog,
                )

    def test_treasure_slot_replacement_unequips_previous_holder(self) -> None:
        # 同一 (兵种, 槽位) 只能有一名持有者：后来者顶替，原持有者自动卸下。
        _, catalog = self._temp_catalog()
        catalog, first = set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        second_uid = next(
            uid
            for uid, general in catalog.generals_by_uid.items()
            if uid != "gan_ning"
            and not general.get("troop_treasure")
            and (general.get("base_aptitudes") or {}).get("CAVALRY")
            not in (None, "S")
        )
        catalog, second = set_troop_treasure(
            {"uid": second_uid, "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        uids = [general["uid"] for general in second["generals"]]
        self.assertEqual(uids, [second_uid, "gan_ning"])
        gan_ning = catalog.generals_by_uid["gan_ning"]
        self.assertIsNone(gan_ning["troop_treasure"])
        self.assertEqual(
            gan_ning["aptitudes"]["CAVALRY"],
            gan_ning["base_aptitudes"]["CAVALRY"],
        )
        # 不同兵种的同号槽位互不冲突（每个兵种页各有两个框）。
        catalog, other = set_troop_treasure(
            {"uid": "sp_guan_yu", "troop_type": "BOW", "slot": 0},
            catalog=catalog,
        )
        self.assertEqual(other["generals"][0]["uid"], "sp_guan_yu")

    def test_treasure_unequip_restores_base(self) -> None:
        _, catalog = self._temp_catalog()
        catalog, _ = set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        catalog, result = set_troop_treasure(
            {"uid": "gan_ning"}, catalog=catalog
        )
        self.assertTrue(result["changed"])
        updated = result["generals"][0]
        self.assertIsNone(updated["troop_treasure"])
        self.assertIsNone(updated["troop_treasure_slot"])
        self.assertEqual(updated["aptitudes"]["CAVALRY"], "A")
        # 卸下再卸下：changed=False 原样返回。
        catalog, result = set_troop_treasure(
            {"uid": "gan_ning"}, catalog=catalog
        )
        self.assertFalse(result["changed"])

    def test_reset_clears_treasure_but_level_up_keeps_it(self) -> None:
        _, catalog = self._temp_catalog()
        catalog, _ = set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        # 升级（写动态配置）不丢宝物。
        catalog, updated = update_general_config(
            {"uid": "gan_ning", "level": 50}, catalog=catalog
        )
        self.assertEqual(updated["troop_treasure"], "CAVALRY")
        # 重置是唯一熄灭入口（用户确认）：清等级同时清宝物。
        catalog, reset = update_general_config(
            {"uid": "gan_ning", "reset": True}, catalog=catalog
        )
        self.assertIsNone(reset["troop_treasure"])
        self.assertIsNone(reset["troop_treasure_slot"])
        self.assertEqual(reset["aptitudes"]["CAVALRY"], "A")

    def test_treasure_survives_general_edit(self) -> None:
        _, catalog = self._temp_catalog()
        catalog, _ = set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        general = catalog.generals_by_uid["gan_ning"]
        catalog, updated = update_general(
            {
                "uid": "gan_ning",
                "base_attributes": general["base_attributes"],
                "growth": general["growth"],
                "aptitudes": general["base_aptitudes"],
            },
            catalog=catalog,
        )
        self.assertEqual(updated["troop_treasure"], "CAVALRY")
        self.assertEqual(updated["aptitudes"]["CAVALRY"], "S")

    def test_treasure_boost_flows_into_battle_config(self) -> None:
        _, catalog = self._temp_catalog()
        catalog, _ = set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        request = {
            "seed": 3,
            "max_rounds": 1,
            "teams": [
                {"generals": [{"uid": "gan_ning", "troops": 3000}]},
                {
                    "generals": [
                        {"uid": "trial_cavalry_commander", "troops": 3000}
                    ]
                },
            ],
        }
        config, _ = build_battle_config(request, catalog=catalog)
        parsed = parse_config(config)
        self.assertEqual(
            parsed.teams[0].generals[0].aptitudes.get("CAVALRY"), "S"
        )

    def test_merged_aptitudes_are_uppercase(self) -> None:
        # 适性字母统一大写（v4.54）：基础数据里的小写在上层输出转大写。
        data_dir, _ = self._temp_catalog()
        generals_path = data_dir / "generals.json"
        document = json.loads(generals_path.read_text(encoding="utf-8"))
        target = document["general_library"]["gan_ning"]
        target["aptitudes"]["SHIELD"] = "a"
        generals_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        catalog = build_catalog(data_dir)
        merged = catalog.generals_by_uid["gan_ning"]
        self.assertEqual(merged["aptitudes"]["SHIELD"], "A")
        self.assertEqual(merged["base_aptitudes"]["SHIELD"], "A")

    def test_arsenal_equipment_frontend_contract(self) -> None:
        # v5.33 库藏：导航 / 路由 / 状态与请求 / 装备库 / 装备铸造 / 弹窗 /
        # 详情装备页签 / 面板加成标注 / 阵容指纹 的前端标记契约。
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        index_html = (web_dir / "index.html").read_text(encoding="utf-8")
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")

        # 导航：顶栏与竖屏抽屉各一个「库藏」入口，且位于「战法库」之后。
        self.assertEqual(index_html.count('data-nav="arsenal"'), 2)
        self.assertGreaterEqual(index_html.count(">库藏</button>"), 2)
        nav_slice = index_html.split('class="top-nav"', 1)[1].split("</nav>", 1)[0]
        self.assertIn('data-nav="arsenal"', nav_slice)
        self.assertLess(
            nav_slice.index('data-nav="skills"'),
            nav_slice.index('data-nav="arsenal"'),
        )
        drawer_slice = index_html.split('id="nav-drawer"', 1)[1].split("</div>", 1)[0]
        self.assertIn('data-nav="arsenal"', drawer_slice)

        # 路由与分发。
        self.assertIn("arsenal: '库藏'", app_js)
        self.assertIn("state.route === 'arsenal'", app_js)
        self.assertIn("function renderArsenalPage", app_js)

        # 状态与请求封装。
        self.assertIn("arsenal: {", app_js)
        self.assertIn("sort: 'quality-desc'", app_js)
        self.assertIn("forgeType: 'weapon'", app_js)
        self.assertIn("openFilter: null", app_js)
        self.assertIn("equipment: null,", app_js)
        self.assertIn("function loadEquipment", app_js)
        self.assertIn("function equipmentAction", app_js)
        self.assertIn("fetch('/api/equipment')", app_js)
        # busy 先复位、后重绘：锻造等按钮不得带着 disabled 留在页面
        #（成功与失败路径都必须走到重绘）。
        action_slice = app_js.split("function equipmentAction", 1)[1].split(
            "function closeEquipmentActionModals", 1
        )[0]
        self.assertIn("state.arsenal.busy = true", action_slice)
        self.assertIn("state.arsenal.busy = false", action_slice)
        self.assertLess(
            action_slice.index("state.arsenal.busy = false"),
            action_slice.index("render();"),
        )
        self.assertLess(
            action_slice.index("closeEquipmentActionModals();"),
            action_slice.index("render();"),
        )
        self.assertIn("if (errorText) showToast(errorText);", action_slice)
        self.assertIn("fetch('/api/equipment', {", app_js)
        self.assertIn("applyUpdatedGenerals(body.generals || [])", app_js)
        self.assertIn("function closeEquipmentActionModals", app_js)

        # 弹窗分发与 updatePickerList 分支。
        modal_slice = app_js.split("function renderModal", 1)[1].split(
            "function renderSkillDetailModal", 1
        )[0]
        self.assertIn("kind === 'equip-pick'", modal_slice)
        self.assertIn("kind === 'equip-item-pick'", modal_slice)
        self.assertIn("kind === 'equip-discard-confirm'", modal_slice)
        picker_slice = app_js.split("function updatePickerList", 1)[1].split(
            "function skillRequiredTroop", 1
        )[0]
        self.assertIn("renderEquipPickList", picker_slice)
        self.assertIn("renderEquipItemPickList", picker_slice)

        # 库藏页渲染（装备库 + 装备铸造）。
        arsenal_slice = app_js.split("function renderArsenalPage", 1)[1].split(
            "function renderEquipmentTab", 1
        )[0]
        for token in (
            'class="arsenal-page"',
            'class="arsenal-head"',
            'class="arsenal-title"',
            'class="arsenal-tabs"',
            'data-action="arsenal-tab"',
            'class="equip-toolbar"',
            'class="equip-filter-item"',
            'data-action="equip-filter"',
            'data-action="equip-filter-pick"',
            'class="equip-filter-menu"',
            "class=\"equip-filter-option ${",
            'class="equip-table"',
            'class="col-quality"',
            'class="equip-row is-quality-${',
            "data-item-id=\"${attr(item.id)}\"",
            'class="equip-glyph"',
            'class="equip-name"',
            'class="equip-detail-inner"',
            'class="equip-attrs"',
            'class="equip-empty"',
            "暂无装备，前往「装备铸造」锻造第一件装备。",
            'class="equip-capacity"',
            "可容纳 <b>",
            "placeholder=\"装备名称\"",
            "data-equip-search",
            'class="forge-layout"',
            'class="forge-types"',
            "class=\"forge-type ${",
            'data-action="forge-type"',
            'class="forge-panel"',
            "铁砧待锻 · 点击下方锻造按钮开炉铸兵",
            'class="forge-current"',
            'class="forge-actions"',
            'data-action="forge-run"',
            'class="forge-take-hint',
            "点击铁砧上的${esc(typeLabel)}图标，取走${esc(typeLabel)}",
            "class=\"forge-result ${",
            'data-action="equip-pick-general"',
            'data-action="equip-unequip"',
            'data-action="equip-to-forge"',
            'data-action="equip-discard"',
            "equip-pick-panel",
            'data-action="equip-pick-apply"',
            "equip-pick-held",
            "equip-confirm-panel",
            'data-action="equip-discard-confirm"',
            "equip-item-panel",
            'data-action="equip-item-pick-apply"',
        ):
            self.assertIn(token, arsenal_slice)
        # 铸造信息区已移除锻造次数、失败概率/品质分布文字框与「放下」按钮。
        self.assertNotIn('class="forge-count"', arsenal_slice)
        self.assertNotIn('class="forge-odds"', arsenal_slice)
        self.assertNotIn('data-action="forge-drop"', arsenal_slice)
        # 三个筛选 item 依次排列（排序 / 类型 / 品质），每个 item 内含按钮
        # 与打开时的菜单，菜单才能定位到各自按钮下方。
        self.assertLess(
            arsenal_slice.index("renderEquipFilterItem('sort')"),
            arsenal_slice.index("renderEquipFilterItem('type')"),
        )
        self.assertLess(
            arsenal_slice.index("renderEquipFilterItem('type')"),
            arsenal_slice.index("renderEquipFilterItem('quality')"),
        )
        item_slice = app_js.split("function renderEquipFilterItem", 1)[1].split(
            "function filteredEquipItems", 1
        )[0]
        self.assertIn("renderEquipFilterButton(filter)", item_slice)
        self.assertIn("renderEquipFilterMenu(filter)", item_slice)

        # 特技标签：未实装的加 is-unimplemented，title 为效果原文。
        helper_slice = app_js.split("function equipAttrsText", 1)[1].split(
            "function renderArsenalPage", 1
        )[0]
        self.assertIn("equip-skill ${unimplemented ? 'is-unimplemented' : ''}", helper_slice)
        self.assertIn("attr(skill.description", helper_slice)
        # 负属性带符号显示：正「统率+15」、负「速度-5」，不得再出现「+-」拼接。
        self.assertIn("function formatSignedBonus", app_js)
        self.assertIn("function equipAttrEntryText", app_js)
        signed_slice = app_js.split("function formatSignedBonus", 1)[1].split(
            "function generalEquipmentSignature", 1
        )[0]
        self.assertIn("Math.abs(number)", signed_slice)
        self.assertIn("number > 0 ? '+' : '-'", signed_slice)
        self.assertNotIn("${label}+${formatEquipBonus", app_js)
        self.assertNotIn('装备加成">+${formatEquipBonus', app_js)
        self.assertIn("formatSignedBonus(bonus)", app_js)

        # 武将详情「装备」页签：占位文案必须消失；持有列表 = 穿戴中（卸下）
        # + 未被穿戴（穿戴，24 件上限 + equip-owned-more 提示）。
        tab_slice = app_js.split("function renderEquipmentTab", 1)[1].split(
            "function pendingAllocationTotal", 1
        )[0]
        self.assertIn('data-action="equip-slot-pick"', tab_slice)
        self.assertIn("equip-slot-name", tab_slice)
        self.assertIn("is-filled", tab_slice)
        self.assertIn('data-action="equip-wear"', tab_slice)
        self.assertIn('data-action="equip-unequip"', tab_slice)
        self.assertIn('class="equip-owned"', tab_slice)
        self.assertIn("equip-owned-row", tab_slice)
        self.assertIn("equip-owned-more", tab_slice)
        self.assertIn("其余装备请点击上方装备槽选择", tab_slice)
        self.assertIn("暂无装备，前往「库藏」锻造第一件装备。", tab_slice)
        self.assertIn("库中暂无可穿戴的装备。", tab_slice)
        self.assertIn("EQUIP_OWNED_UNWORN_LIMIT", app_js)
        self.assertNotIn("暂未开放", tab_slice)
        self.assertNotIn("装备系统暂未开放", app_js)

        # 点击处理分支。
        view_click = app_js.split("function handleViewClick", 1)[1].split(
            "function handleViewChange", 1
        )[0]
        for action in (
            "arsenal-tab",
            "equip-filter",
            "equip-filter-pick",
            "equip-pick-general",
            "equip-to-forge",
            "equip-unequip",
            "equip-discard",
            "equip-reload",
            "forge-type",
            "forge-run",
        ):
            self.assertIn(f"action === '{action}'", view_click)
        self.assertNotIn("action === 'forge-drop'", view_click)
        modal_click = app_js.split("function handleModalClick", 1)[1].split(
            "function handleModalInput", 1
        )[0]
        for action in (
            "equip-slot-pick",
            "equip-item-pick-apply",
            "equip-wear",
            "equip-unequip",
            "equip-pick-apply",
            "equip-discard-confirm",
        ):
            self.assertIn(f"action === '{action}'", modal_click)

        # 库藏搜索输入分支（含 IME 延迟重绘）。
        view_input = app_js.split("function handleViewInput", 1)[1].split(
            "function handleModalClick", 1
        )[0]
        self.assertIn("data-equip-search", view_input)
        self.assertIn("libraryIme.scope !== 'arsenal'", view_input)

        # 阵容指纹：每槽带 equipment 签名（换装 / 重锻后旧战报失效）；
        # 装备数据晚到时重算指纹，旧战报不因数据晚到被误判过期。
        slot_slice = app_js.split("function lineupSlotData", 1)[1].split(
            "function lineupFingerprint", 1
        )[0]
        self.assertIn("equipment: generalEquipmentSignature(slot.general.uid)", slot_slice)
        self.assertIn("function generalEquipmentSignature", app_js)
        self.assertIn("function settleEquipmentFingerprint", app_js)
        self.assertIn("settleEquipmentFingerprint();", app_js)

        # 面板 / 卡片属性：装备加成金色标注。
        self.assertIn("function equipmentBonusFor", app_js)
        self.assertIn("function statValueWithBonus", app_js)
        self.assertIn('class="attr-equip-bonus"', app_js)

    def test_forge_animation_and_audio_frontend_contract(self) -> None:
        # 铸造动画与音效集成契约（forge_art / forge_audio / forge_fx 接线与降级保护）。
        web_dir = DATA_DIR.parent / "battle_arena" / "web"
        index_html = (web_dir / "index.html").read_text(encoding="utf-8")
        app_js = (web_dir / "app.js").read_text(encoding="utf-8")

        # index.html 必须按顺序加载 /forge_art.js → /forge_audio.js → /forge_fx.js → /app.js。
        script_order = [
            '<script src="/forge_art.js"></script>',
            '<script src="/forge_audio.js"></script>',
            '<script src="/forge_fx.js"></script>',
            '<script src="/app.js"></script>',
        ]
        for tag in script_order:
            self.assertIn(tag, index_html)
        for earlier, later in zip(script_order, script_order[1:]):
            self.assertLess(
                index_html.index(earlier),
                index_html.index(later),
            )

        # app.js 接线契约（含点击铁砧取走装备与动画降级）。
        for token in (
            "runForgeWithFx",
            "mountForgeStage",
            "takeForgeSlotItem",
            "playTakeOut",
            "onTakeItem",
            "forge-take-hint",
            "data-forge-stage",
            "data-forge-info",
            "unlockAudio",
            "playForge",
            "abort",
            "forgeStageSnapshot",
            "renderForgeInfoInner",
            "dismissForgeResult",
        ):
            self.assertIn(token, app_js)

        # render() 末尾调用 mountForgeStage()。
        render_slice = app_js.split("function render()", 1)[1].split(
            "function renderBuilder", 1
        )[0]
        self.assertIn("mountForgeStage();", render_slice)

        # 强制校验三模块（forge_art / forge_audio / forge_fx）与写实水墨背景均落盘且契约完备。
        forge_bg_path = web_dir / "forge_stage_bg.jpg"
        self.assertTrue(forge_bg_path.is_file(), "缺少 forge_stage_bg.jpg")
        self.assertGreater(forge_bg_path.stat().st_size, 50000)

        forge_hammer_path = web_dir / "forge_hammer.png"
        self.assertTrue(forge_hammer_path.is_file(), "缺少 forge_hammer.png")
        self.assertGreater(forge_hammer_path.stat().st_size, 10000)

        forge_art_path = web_dir / "forge_art.js"
        self.assertTrue(forge_art_path.is_file(), "缺少 forge_art.js")
        forge_art_js = forge_art_path.read_text(encoding="utf-8")
        for token in (
            "ForgeArt",
            "FURNACE_BACK_SVG",
            "FURNACE_FRONT_SVG",
            "ANVIL_SVG",
            "BILLET_SVG",
            "HAMMER_HTML",
            "HAMMER_SVG",
            "RUNES_SVG",
            "CRACKS_SVG",
            "getSilhouetteKey",
            "getSilhouetteMarkup",
            "renderCalligraphySVG",
            "weapon_blade",
            "weapon_sword",
            "weapon_halberd",
            "weapon_spear",
            "weapon_bow",
            "weapon_fan",
            "weapon_staff",
            "armor_helm",
            "armor_robe",
            "armor_mirror",
            "armor_plate",
            "mount_chariot",
            "mount_horse",
            "treasure_scroll",
            "treasure_jade",
            "treasure_vessel",
            "treasure_talisman",
        ):
            self.assertIn(token, forge_art_js)

        forge_audio_path = web_dir / "forge_audio.js"
        self.assertTrue(forge_audio_path.is_file(), "缺少 forge_audio.js")
        forge_audio_js = forge_audio_path.read_text(encoding="utf-8")
        for token in (
            "ForgeAudio",
            "preload",
            "unlock",
            "syncMute",
            "fadeOutContinuous",
            "playBellows",
            "playHammerHit",
            "playChargeHum",
            "playRevealOk",
            "playRevealUpgrade",
            "playRevealLegendary",
            "playRevealReroll",
            "playRevealFail",
            "playSkipTap",
            "playTakeItem",
            "/sfx/anvil_hit_1.mp3",
            "/sfx/anvil_hit_2.mp3",
            "/sfx/anvil_hit_3.mp3",
            "/sfx/forge_break.mp3",
        ):
            self.assertIn(token, forge_audio_js)

        sfx_dir = web_dir / "sfx"
        for sfx_name in (
            "anvil_hit_1.mp3",
            "anvil_hit_2.mp3",
            "anvil_hit_3.mp3",
            "forge_break.mp3",
        ):
            sfx_file = sfx_dir / sfx_name
            self.assertTrue(sfx_file.is_file(), f"缺少锻造音效采样 {sfx_name}")
            self.assertGreater(sfx_file.stat().st_size, 1000)

        forge_fx_path = web_dir / "forge_fx.js"
        self.assertTrue(forge_fx_path.is_file(), "缺少 forge_fx.js")
        forge_fx_js = forge_fx_path.read_text(encoding="utf-8")
        for token in (
            "ForgeFX",
            "unlockAudio",
            "getPrefs",
            "setPref",
            "getSilhouetteKey",
            "mount",
            "playForge",
            "playTakeOut",
            "abort",
            "forge-fire-canvas",
            "is-interactive",
            "is-taking",
            "Array.isArray(items)",
            "/forge_stage_bg.jpg",
            "forge-scene",
            "forge-beam-canvas",
            "匠神赐福",
            "神兵降世",
            "珍品铸成",
            "特技觉醒",
            "品质提升",
        ):
            self.assertIn(token, forge_fx_js)

        # 校验 styles.css 含放大锻造舞台与取走提示核心样式且花括号配平。
        styles_path = web_dir / "styles.css"
        self.assertTrue(styles_path.is_file(), "缺少 styles.css")
        styles_css = styles_path.read_text(encoding="utf-8")
        self.assertEqual(styles_css.count("{"), styles_css.count("}"))
        for token in (
            ".forge-stage",
            ".forge-scene",
            ".forge-bg-img",
            ".forge-furnace",
            "canvas.forge-fire-canvas",
            "canvas.forge-beam-canvas",
            ".forge-anvil-wrap",
            ".forge-hammer-wrap",
            ".forge-silhouette.is-interactive",
            ".forge-silhouette.is-taking",
            ".forge-take-hint",
            ".forge-stamp.is-pinned",
            "@keyframes forge-hammer-swing-3",
        ):
            self.assertIn(token, styles_css)


if __name__ == "__main__":
    unittest.main()
