from __future__ import annotations

import unittest
from pathlib import Path

from PIL import Image

from mecharashi.backpack_craft import (
    MATERIAL_CELL_CENTERS,
    BackpackCraftAutomation,
    BackpackCraftConfig,
)
from mecharashi.backpack_data import (
    BACKPACK_MATERIAL_LABELS,
    BACKPACK_MATERIAL_SLOTS,
    BACKPACK_RANDOM_A_TARGET,
    DEFAULT_BACKPACK_CATEGORY,
    DEFAULT_BACKPACK_TARGET,
    backpack_categories,
    backpack_category,
    backpack_item,
    load_backpack_catalog,
)
from mecharashi.resolution import RESOLUTION_KEYS, get_profile

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class BackpackCatalogTests(unittest.TestCase):
    def test_catalog_has_all_categories_and_items(self) -> None:
        catalog = load_backpack_catalog()
        categories = backpack_categories(catalog)
        self.assertEqual(len(categories), 5)
        self.assertEqual(
            [len(category["items"]) for category in categories],
            [11, 8, 7, 12, 12],
        )
        self.assertEqual(
            sum(len(category["items"]) for category in categories), 50
        )

    def test_basic_random_a_and_repair_are_present(self) -> None:
        basic = backpack_category("basic")
        ids = [str(item["id"]) for item in basic["items"]]
        self.assertIn("basic_random_a", ids)
        self.assertIn("basic_repair", ids)
        category, item, index = backpack_item("basic", "basic_random_a")
        self.assertEqual(category["key"], "basic")
        self.assertEqual(item["list_name"], "随机A级背包")
        self.assertEqual(index, 6)

    def test_random_a_is_the_default_target(self) -> None:
        self.assertEqual(DEFAULT_BACKPACK_CATEGORY, "basic")
        self.assertEqual(DEFAULT_BACKPACK_TARGET, BACKPACK_RANDOM_A_TARGET)
        self.assertEqual(len(BACKPACK_MATERIAL_LABELS), 12)
        self.assertEqual(BACKPACK_MATERIAL_SLOTS, 4)


class BackpackCraftConfigTests(unittest.TestCase):
    def test_defaults(self) -> None:
        config = BackpackCraftConfig()
        self.assertEqual(config.category, "basic")
        self.assertEqual(config.target, "basic_random_a")
        self.assertEqual(config.count, 1)
        self.assertTrue(config.craft)
        self.assertEqual(len(MATERIAL_CELL_CENTERS), 12)


class BackpackAssetTests(unittest.TestCase):
    REQUIRED = (
        "home_settings.png",
        "home_workshop.png",
        "home_button.png",
        "material_checkbox.png",
        "material_close.png",
        "craft_button_enabled.png",
        "craft_result_header.png",
        "tutorial_ack.png",
    )

    def test_templates_exist_for_all_resolutions(self) -> None:
        for key in RESOLUTION_KEYS:
            profile = get_profile(key)
            backpack = profile.template_root() / "backpack_craft"
            for name in self.REQUIRED:
                self.assertTrue(
                    (backpack / name).is_file(),
                    f"{key} 缺少模板 {name}",
                )
            for digit in range(10):
                self.assertTrue(
                    (backpack / "digits" / f"{digit}.png").is_file(),
                    f"{key} 缺少数字模板 {digit}",
                )
            self.assertTrue(
                (profile.template_root() / "home_settings.png").is_file(),
                f"{key} 缺少设置齿轮定位模板",
            )

    def test_digit_templates_recognize_themselves(self) -> None:
        automation = BackpackCraftAutomation(
            game_exe=Path("unused.exe"),
            window_cfg={},
            templates_dir=PROJECT_ROOT / "templates",
            boss_templates_dir=PROJECT_ROOT / "templates" / "boss_raid",
            backpack_templates_dir=PROJECT_ROOT / "templates" / "backpack_craft",
        )
        for digit in range(10):
            path = (
                PROJECT_ROOT / "templates"
                / "backpack_craft"
                / "digits"
                / f"{digit}.png"
            )
            image = Image.open(path).convert("L")
            self.assertEqual(
                automation._classify_material_digit(image), str(digit)
            )


if __name__ == "__main__":
    unittest.main()
