from __future__ import annotations

import unittest
from pathlib import Path

from mecharashi.config import load_config
from mecharashi.tactical_sim import TacticalSimAutomation, TacticalSimConfig
from mecharashi.task_model import (
    TACTICAL_CHIP_COLOR_ORDER,
    TACTICAL_CHIP_COLORS,
    TACTICAL_CHIP_TYPE_ORDER,
    TACTICAL_CHIP_TYPES,
)

ROOT = Path(__file__).resolve().parents[1]


class TacticalSimTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = load_config(ROOT / "config.json")
        paths = config.section("paths")
        window = config.section("window").get("game", {})
        cls.automation = TacticalSimAutomation(
            game_exe=config.resolve_path(paths["client_exe"]),
            window_cfg=window,
            templates_dir=config.template_dir(),
            boss_templates_dir=config.template_dir() / "boss_raid",
            tactical_templates_dir=config.template_dir() / "tactical_sim",
        )

    def test_chip_options_are_ordered_like_the_game(self) -> None:
        self.assertEqual(
            TACTICAL_CHIP_TYPE_ORDER, ("gamma_plus", "gamma", "beta", "alpha")
        )
        self.assertEqual(TACTICAL_CHIP_COLOR_ORDER, ("red", "blue", "yellow"))
        self.assertEqual(set(self.automation._type_templates), set(TACTICAL_CHIP_TYPE_ORDER))
        self.assertEqual(
            set(self.automation._color_templates), set(TACTICAL_CHIP_COLOR_ORDER)
        )

    def test_required_templates_are_loaded(self) -> None:
        required = {
            "expand_header",
            "nav_battle_expand",
            "card_tactical",
            "auto_entry",
            "auto_page_marker",
            "auto_confirm_enabled",
            "ticket_prompt_text",
            "energy_prompt_title",
            "reward_header",
            "home_icon",
        }
        self.assertTrue(required.issubset(self.automation._templates))

    def test_chip_icons_exist(self) -> None:
        for info in TACTICAL_CHIP_TYPES.values():
            self.assertTrue((ROOT / "assets" / info["icon"]).is_file())
        for info in TACTICAL_CHIP_COLORS.values():
            self.assertTrue((ROOT / "assets" / info["icon"]).is_file())

    def test_config_defaults(self) -> None:
        config = TacticalSimConfig()
        self.assertEqual(config.count, 1)
        self.assertFalse(config.use_tickets)
        self.assertFalse(config.use_stamina_potions)
        self.assertEqual(config.chip_type, "gamma_plus")
        self.assertEqual(config.chip_color, "red")


if __name__ == "__main__":
    unittest.main()
