from __future__ import annotations

import unittest
from pathlib import Path

from mecharashi.config import load_config
from mecharashi.frontline_trial import (
    CONTENT_BUTTON_X,
    FrontlineTrialAutomation,
    FrontlineTrialConfig,
)
from mecharashi.task_model import (
    FRONTIER_CATEGORIES,
    FRONTIER_STAGES,
    FRONTIER_SWEEP_CONTENT_ORDER,
    FRONTIER_SWEEP_CONTENTS,
)

ROOT = Path(__file__).resolve().parents[1]


class FrontlineTrialTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = load_config(ROOT / "config.json")
        paths = config.section("paths")
        window = config.section("window").get("game", {})
        cls.automation = FrontlineTrialAutomation(
            game_exe=config.resolve_path(paths["client_exe"]),
            window_cfg=window,
            templates_dir=config.template_dir(),
            boss_templates_dir=config.template_dir() / "boss_raid",
            frontline_templates_dir=config.template_dir() / "frontline_trial",
        )

    def test_stage_grouping_matches_the_game(self) -> None:
        self.assertEqual(
            FRONTIER_CATEGORIES["component"]["stages"],
            (
                "chase_retreat",
                "beach_landing",
                "tiger_swallow",
                "step_hardship",
                "chase_north",
                "contest",
                "prepare_rain",
                "past_reappear",
                "persist",
                "block_east",
            ),
        )
        self.assertEqual(
            FRONTIER_CATEGORIES["base"]["stages"],
            ("life_death", "escape_fail", "care_lose", "dawn_moment", "dawn_light"),
        )
        self.assertEqual(
            [FRONTIER_STAGES[key]["label"] for key in FRONTIER_CATEGORIES["base"]["stages"]],
            ["生死与共", "插翅难逃", "顾此失彼", "破晓时刻", "黎明曙光"],
        )

    def test_sweep_contents_are_ordered_like_the_game(self) -> None:
        self.assertEqual(
            FRONTIER_SWEEP_CONTENT_ORDER,
            ("comprehensive", "light", "medium", "heavy"),
        )
        self.assertEqual(
            [FRONTIER_SWEEP_CONTENTS[key]["label"] for key in FRONTIER_SWEEP_CONTENT_ORDER],
            ["综合组件寻获", "轻型组件寻获", "中型组件寻获", "重型组件寻获"],
        )

    def test_all_stage_templates_exist(self) -> None:
        self.assertEqual(len(self.automation._stage_templates), len(FRONTIER_STAGES))
        for stage_id in FRONTIER_STAGES:
            self.assertIn(stage_id, self.automation._stage_templates)

    def test_required_templates_are_loaded(self) -> None:
        required = {
            "frontline_header",
            "card_frontline",
            "sweep_content_title",
            "content_locked",
            "row_sweep_button",
            "reward_cancel",
            "ticket_prompt_sweep",
            "expand_header",
            "nav_battle_expand",
            "energy_prompt_title",
            "reward_header",
            "home_icon",
        }
        self.assertTrue(required.issubset(self.automation._templates))

    def test_content_button_centers_are_left_of_the_battle_column(self) -> None:
        self.assertEqual(CONTENT_BUTTON_X["comprehensive"], 529)
        self.assertEqual(CONTENT_BUTTON_X["heavy"], 2029)
        self.assertEqual(set(CONTENT_BUTTON_X), set(FRONTIER_SWEEP_CONTENTS))

    def test_config_defaults(self) -> None:
        config = FrontlineTrialConfig()
        self.assertEqual(config.category, "component")
        self.assertEqual(config.stage, "chase_retreat")
        self.assertEqual(config.sweep_content, "comprehensive")
        self.assertEqual(config.count, 1)
        self.assertFalse(config.use_tickets)
        self.assertFalse(config.use_stamina_potions)


if __name__ == "__main__":
    unittest.main()
