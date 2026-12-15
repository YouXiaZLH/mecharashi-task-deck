from __future__ import annotations

import unittest
from pathlib import Path

from mecharashi.boss_raid import BossRaidAutomation, BossRaidConfig
from mecharashi.config import load_config
from mecharashi.task_model import (
    BOSS_CROSSROAD_STAGE,
    BOSS_DROP_RANGES,
    BOSS_STAGE_NAMES,
    DEFAULT_BOSS_DROP_RANGE,
    DEFAULT_BOSS_RECORD,
)

ROOT = Path(__file__).resolve().parents[1]


class BossRaidTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = load_config(ROOT / "config.json")
        paths = config.section("paths")
        window = config.section("window").get("game", {})
        cls.automation = BossRaidAutomation(
            game_exe=config.resolve_path(paths["client_exe"]),
            window_cfg=window,
            templates_dir=config.template_dir(),
            boss_templates_dir=config.template_dir() / "boss_raid",
        )

    def test_stage_list_has_seventeen_templates(self) -> None:
        self.assertEqual(len(BOSS_STAGE_NAMES), 17)
        self.assertEqual(set(self.automation._stage_templates), set(BOSS_STAGE_NAMES))
        self.assertEqual(BOSS_STAGE_NAMES[-1], BOSS_CROSSROAD_STAGE)

    def test_prompt_templates_are_loaded(self) -> None:
        required = {
            "boss_header",
            "boss_home_icon",
            "stage_sweep_text",
            "stage_ticket_cost",
            "record_header",
            "reward_header",
            "reward_ticket_cost",
            "ticket_prompt_text",
            "energy_prompt_title",
            "drop_menu_header",
        }
        self.assertTrue(required.issubset(self.automation._templates))

    def test_drop_range_icons_exist(self) -> None:
        for drop_id, info in BOSS_DROP_RANGES.items():
            self.assertIn(drop_id, BOSS_DROP_RANGES)
            self.assertTrue((ROOT / "assets" / info["icon"]).is_file())

    def test_boss_config_defaults(self) -> None:
        config = BossRaidConfig(stage=BOSS_CROSSROAD_STAGE)
        self.assertEqual(config.count, 1)
        self.assertFalse(config.use_tickets)
        self.assertFalse(config.use_stamina_potions)
        self.assertEqual(config.battle_record, DEFAULT_BOSS_RECORD)
        self.assertEqual(config.drop_range, DEFAULT_BOSS_DROP_RANGE)

    def test_sweep_button_and_prompt_clicks_do_not_overlap(self) -> None:
        from mecharashi.boss_raid import (
            REWARD_AGAIN,
            TICKET_PROMPT_CANCEL,
            TICKET_PROMPT_CONFIRM,
        )

        # Ticket-prompt confirmation buttons occupy x≈1362..1655,
        # y≈882..966 in the calibrated 2560x1351 client area.  The "再次扫荡"
        # click point must be inside the reward button but to the right of
        # those prompt buttons.
        self.assertGreater(REWARD_AGAIN[0], 1655)
        self.assertGreater(REWARD_AGAIN[1], 966)
        self.assertLess(TICKET_PROMPT_CONFIRM[0], 1655)
        self.assertLess(TICKET_PROMPT_CANCEL[0], 1200)


if __name__ == "__main__":
    unittest.main()
