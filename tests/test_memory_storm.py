from __future__ import annotations

import unittest
from pathlib import Path

from mecharashi.config import load_config
from mecharashi.memory_storm import (
    MODE_CLICK,
    MemoryStormAutomation,
    MemoryStormConfig,
)
from mecharashi.task_model import MEMORY_MODES, MEMORY_MODE_ORDER

ROOT = Path(__file__).resolve().parents[1]


class MemoryStormTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        config = load_config(ROOT / "config.json")
        paths = config.section("paths")
        window = config.section("window").get("game", {})
        cls.automation = MemoryStormAutomation(
            game_exe=config.resolve_path(paths["client_exe"]),
            window_cfg=window,
            templates_dir=config.template_dir(),
            boss_templates_dir=config.template_dir() / "boss_raid",
            memory_templates_dir=config.template_dir() / "memory_storm",
        )

    def test_outer_modes_are_ordered_like_the_game(self) -> None:
        self.assertEqual(
            MEMORY_MODE_ORDER, ("union", "hunter", "legacy", "storm")
        )
        self.assertEqual(
            [MEMORY_MODES[key]["label"] for key in MEMORY_MODE_ORDER],
            ["联军特训", "猎者考验", "遗产之境", "风暴阴影"],
        )
        self.assertEqual(set(self.automation._mode_templates), set(MEMORY_MODES))
        self.assertEqual(
            set(MODE_CLICK), set(MEMORY_MODES)
        )

    def test_required_templates_are_loaded(self) -> None:
        required = {
            "memory_header",
            "card_memory_storm",
            "sweep_button",
            "reward_cancel",
            "expand_header",
            "nav_battle_expand",
            "energy_prompt_title",
            "reward_header",
            "home_icon",
        }
        self.assertTrue(required.issubset(self.automation._templates))

    def test_config_defaults(self) -> None:
        config = MemoryStormConfig()
        self.assertEqual(config.mode, "storm")
        self.assertEqual(config.count, 1)
        self.assertFalse(config.use_stamina_potions)
        self.assertFalse(hasattr(config, "use_tickets"))


if __name__ == "__main__":
    unittest.main()
