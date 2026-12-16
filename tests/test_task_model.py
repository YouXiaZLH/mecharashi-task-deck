from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from mecharashi.task_model import (
    DEFAULT_FRONTIER_CATEGORY,
    DEFAULT_FRONTIER_STAGE,
    DEFAULT_FRONTIER_SWEEP_CONTENT,
    DEFAULT_MEMORY_MODE,
    DEFAULT_TACTICAL_CHIP_COLOR,
    DEFAULT_TACTICAL_CHIP_TYPE,
    FRONTIER_CATEGORIES,
    MEMORY_MODES,
    MEMORY_MODE_ORDER,
    TASK_LIST,
    TASKS,
    GuiState,
)


class GuiStateTests(unittest.TestCase):
    def test_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
        self.assertEqual(
            [task.label for task in TASK_LIST],
            ["开始游戏", "首领剿灭", "战术模拟", "前线试炼", "记忆风暴", "背包制作"],
        )
        self.assertTrue(state.enabled["start_game"])
        self.assertFalse(state.enabled["boss_raid"])
        self.assertEqual(state.stages["boss_raid"], "十字路往事")
        self.assertEqual(state.boss_raid["count"], 1)
        self.assertEqual(state.boss_raid["battle_record"], "01")
        self.assertFalse(state.boss_raid["use_tickets"])
        self.assertFalse(state.boss_raid["use_stamina_potions"])
        self.assertTrue(TASKS["tactical_sim"].implemented)
        self.assertEqual(state.tactical_sim["count"], 1)
        self.assertFalse(state.tactical_sim["use_tickets"])
        self.assertFalse(state.tactical_sim["use_stamina_potions"])
        self.assertEqual(
            state.tactical_sim["chip_type"], DEFAULT_TACTICAL_CHIP_TYPE
        )
        self.assertEqual(
            state.tactical_sim["chip_color"], DEFAULT_TACTICAL_CHIP_COLOR
        )
        self.assertTrue(TASKS["frontline_trial"].implemented)
        self.assertTrue(TASKS["memory_storm"].implemented)
        self.assertTrue(all(task.implemented for task in TASK_LIST))
        self.assertEqual(
            state.memory_storm["mode"], DEFAULT_MEMORY_MODE
        )
        self.assertEqual(state.memory_storm["count"], 1)
        self.assertFalse(state.memory_storm["use_stamina_potions"])
        self.assertEqual(state.memory_storm.get("use_tickets"), None)
        self.assertEqual(
            state.frontline_trial["category"], DEFAULT_FRONTIER_CATEGORY
        )
        self.assertEqual(state.frontline_trial["stage"], DEFAULT_FRONTIER_STAGE)
        self.assertEqual(
            state.frontline_trial["sweep_content"],
            DEFAULT_FRONTIER_SWEEP_CONTENT,
        )
        self.assertEqual(state.frontline_trial["count"], 1)
        self.assertFalse(state.frontline_trial["use_tickets"])
        self.assertFalse(state.frontline_trial["use_stamina_potions"])
        self.assertEqual(
            [len(FRONTIER_CATEGORIES[key]["stages"]) for key in ("component", "base")],
            [10, 5],
        )
        self.assertEqual(
            [MEMORY_MODES[key]["label"] for key in MEMORY_MODE_ORDER],
            ["联军特训", "猎者考验", "遗产之境", "风暴阴影"],
        )
        self.assertEqual(state.backpack["category"], "basic")
        self.assertEqual(state.backpack["target"], "basic_random_a")
        self.assertEqual(state.backpack["count"], 1)
        self.assertTrue(state.backpack["craft"])
        self.assertTrue(TASKS["backpack"].implemented)

    def test_stage_save_roundtrip_and_preset(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            state = GuiState(path)
            state.set_enabled("boss_raid", True)
            state.set_stage("boss_raid", "野蛮生长")
            state.boss_raid.update(
                {
                    "count": 15,
                    "use_tickets": True,
                    "use_stamina_potions": True,
                    "battle_record": "03",
                    "drop_range": "drop_2",
                }
            )
            state.save()

            loaded = GuiState(path)
            self.assertTrue(loaded.enabled["boss_raid"])
            self.assertEqual(loaded.stages["boss_raid"], "野蛮生长")
            self.assertEqual(loaded.boss_raid["count"], 15)
            self.assertTrue(loaded.boss_raid["use_tickets"])
            self.assertTrue(loaded.boss_raid["use_stamina_potions"])
            self.assertEqual(loaded.boss_raid["battle_record"], "03")
            self.assertEqual(loaded.boss_raid["drop_range"], "drop_2")

    def test_blank_stage_falls_back_to_auto(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
            self.assertEqual(state.set_stage("memory_storm", "   "), "自动选择")

    def test_invalid_json_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            path.write_text("{not json", encoding="utf-8")
            state = GuiState(path)
        self.assertTrue(state.enabled["start_game"])
        self.assertIn("boss_raid", TASKS)

    def test_queue_only_contains_enabled_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
            state.set_enabled("memory_storm", True)
            state.set_stage("memory_storm", "当前关卡")
            payload = state.queue_payload()
        ids = [item["id"] for item in payload["tasks"]]
        self.assertEqual(ids, ["start_game", "memory_storm"])
        memory = payload["tasks"][1]
        self.assertEqual(memory["stage"], "风暴阴影")
        self.assertTrue(memory["implemented"])
        self.assertEqual(
            memory["config"],
            {
                "count": 1,
                "use_stamina_potions": False,
                "mode": "storm",
            },
        )
        self.assertEqual(json.loads(json.dumps(payload))["tasks"], payload["tasks"])

    def test_boss_queue_includes_sweep_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
            state.set_enabled("boss_raid", True)
            state.set_stage("boss_raid", "十字路往事")
            state.boss_raid.update(
                {
                    "count": 12,
                    "use_tickets": True,
                    "use_stamina_potions": True,
                    "battle_record": "01",
                    "drop_range": "drop_4",
                }
            )
            payload = state.queue_payload()
        boss = next(item for item in payload["tasks"] if item["id"] == "boss_raid")
        self.assertTrue(boss["implemented"])
        self.assertEqual(boss["stage"], "十字路往事")
        self.assertEqual(
            boss["config"],
            {
                "count": 12,
                "use_tickets": True,
                "use_stamina_potions": True,
                "battle_record": "01",
                "drop_range": "drop_4",
            },
        )

    def test_frontline_queue_includes_sweep_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
            state.set_enabled("frontline_trial", True)
            state.frontline_trial.update(
                {
                    "count": 4,
                    "use_tickets": True,
                    "use_stamina_potions": True,
                    "category": "component",
                    "stage": "prepare_rain",
                    "sweep_content": "medium",
                }
            )
            payload = state.queue_payload()
        frontline = next(
            item for item in payload["tasks"] if item["id"] == "frontline_trial"
        )
        self.assertTrue(frontline["implemented"])
        self.assertEqual(frontline["stage"], "未雨绸缪")
        self.assertEqual(
            frontline["config"],
            {
                "count": 4,
                "use_tickets": True,
                "use_stamina_potions": True,
                "category": "component",
                "stage": "prepare_rain",
                "sweep_content": "medium",
            },
        )

    def test_invalid_frontline_settings_fall_back(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            path.write_text(
                json.dumps(
                    {
                        "frontline_trial": {
                            "count": 0,
                            "use_tickets": 1,
                            "use_stamina_potions": 0,
                            "category": "nope",
                            "stage": "nope",
                            "sweep_content": "nope",
                        }
                    }
                ),
                encoding="utf-8",
            )
            state = GuiState(path)
        self.assertEqual(
            state.frontline_trial["category"], DEFAULT_FRONTIER_CATEGORY
        )
        self.assertEqual(state.frontline_trial["stage"], DEFAULT_FRONTIER_STAGE)
        self.assertEqual(
            state.frontline_trial["sweep_content"],
            DEFAULT_FRONTIER_SWEEP_CONTENT,
        )
        self.assertEqual(state.frontline_trial["count"], 1)
        self.assertTrue(state.frontline_trial["use_tickets"])
        self.assertFalse(state.frontline_trial["use_stamina_potions"])

    def test_memory_queue_includes_sweep_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
            state.set_enabled("memory_storm", True)
            state.memory_storm.update(
                {
                    "count": 4,
                    "use_stamina_potions": True,
                    "mode": "hunter",
                }
            )
            payload = state.queue_payload()
        memory = next(
            item for item in payload["tasks"] if item["id"] == "memory_storm"
        )
        self.assertTrue(memory["implemented"])
        self.assertEqual(memory["stage"], "猎者考验")
        self.assertEqual(
            memory["config"],
            {
                "count": 4,
                "use_stamina_potions": True,
                "mode": "hunter",
            },
        )

    def test_backpack_queue_includes_craft_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
            state.set_enabled("backpack", True)
            state.backpack.update(
                {
                    "category": "basic",
                    "target": "basic_random_a",
                    "count": 3,
                    "craft": True,
                }
            )
            payload = state.queue_payload()
        backpack = next(
            item for item in payload["tasks"] if item["id"] == "backpack"
        )
        self.assertTrue(backpack["implemented"])
        self.assertEqual(backpack["stage"], "基础背包制作 / 随机A级背包")
        self.assertEqual(
            backpack["config"],
            {
                "category": "basic",
                "target": "basic_random_a",
                "count": 3,
                "craft": True,
            },
        )

    def test_invalid_memory_settings_fall_back(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            path.write_text(
                json.dumps(
                    {
                        "memory_storm": {
                            "count": 0,
                            "use_stamina_potions": 1,
                            "mode": "nope",
                        }
                    }
                ),
                encoding="utf-8",
            )
            state = GuiState(path)
        self.assertEqual(state.memory_storm["mode"], DEFAULT_MEMORY_MODE)
        self.assertEqual(state.memory_storm["count"], 1)
        self.assertTrue(state.memory_storm["use_stamina_potions"])

    def test_tactical_queue_includes_auto_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = GuiState(Path(directory) / "gui_state.json")
            state.set_enabled("tactical_sim", True)
            state.tactical_sim.update(
                {
                    "count": 3,
                    "use_tickets": True,
                    "use_stamina_potions": True,
                    "chip_type": "beta",
                    "chip_color": "blue",
                }
            )
            payload = state.queue_payload()
        tactical = next(
            item for item in payload["tasks"] if item["id"] == "tactical_sim"
        )
        self.assertTrue(tactical["implemented"])
        self.assertIsNone(tactical["stage"])
        self.assertEqual(
            tactical["config"],
            {
                "count": 3,
                "use_tickets": True,
                "use_stamina_potions": True,
                "chip_type": "beta",
                "chip_color": "blue",
            },
        )

    def test_invalid_tactical_settings_fall_back(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            path.write_text(
                json.dumps(
                    {
                        "tactical_sim": {
                            "count": 0,
                            "use_tickets": 1,
                            "use_stamina_potions": 0,
                            "chip_type": "nope",
                            "chip_color": "nope",
                        }
                    }
                ),
                encoding="utf-8",
            )
            state = GuiState(path)
        self.assertEqual(state.tactical_sim["count"], 1)
        self.assertTrue(state.tactical_sim["use_tickets"])
        self.assertFalse(state.tactical_sim["use_stamina_potions"])
        self.assertEqual(
            state.tactical_sim["chip_type"], DEFAULT_TACTICAL_CHIP_TYPE
        )
        self.assertEqual(
            state.tactical_sim["chip_color"], DEFAULT_TACTICAL_CHIP_COLOR
        )

    def test_old_boss_placeholder_is_migrated(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            path.write_text(
                json.dumps({"stages": {"boss_raid": "自动选择"}}),
                encoding="utf-8",
            )
            state = GuiState(path)
        self.assertEqual(state.stages["boss_raid"], "十字路往事")

    def test_invalid_boss_settings_fall_back(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            path.write_text(
                json.dumps(
                    {
                        "stages": {"boss_raid": "不存在"},
                        "boss_raid": {
                            "count": 9999,
                            "use_tickets": 1,
                            "use_stamina_potions": 0,
                            "battle_record": "99",
                            "drop_range": "nope",
                        },
                    }
                ),
                encoding="utf-8",
            )
            state = GuiState(path)
        self.assertEqual(state.stages["boss_raid"], "十字路往事")
        self.assertEqual(state.boss_raid["count"], 999)
        self.assertTrue(state.boss_raid["use_tickets"])
        self.assertFalse(state.boss_raid["use_stamina_potions"])
        self.assertEqual(state.boss_raid["battle_record"], "01")
        self.assertEqual(state.boss_raid["drop_range"], "drop_4")


if __name__ == "__main__":
    unittest.main()
