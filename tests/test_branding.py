from __future__ import annotations

import unittest
from pathlib import Path

from PIL import Image

import gui


class BrandingTests(unittest.TestCase):
    def test_window_title_and_brand(self) -> None:
        self.assertEqual(gui.WINDOW_TITLE, "哈维船长")
        self.assertEqual(gui.BRAND_NAME, "哈维船长")
        self.assertEqual(gui.BRAND_SUBTITLE, "CAPTAIN HARVEY")

    def test_character_asset_exists(self) -> None:
        asset = Path(__file__).resolve().parent.parent / "assets" / "harvey-captain.png"
        self.assertTrue(asset.is_file())
        with Image.open(asset) as image:
            self.assertEqual(image.size, (835, 736))

    def test_window_icon_and_logo_are_square(self) -> None:
        root = Path(__file__).resolve().parent.parent / "assets"
        with Image.open(root / "app-icon.png") as icon:
            self.assertEqual(icon.size, (256, 256))
        with Image.open(root / "brand-logo.png") as logo:
            self.assertEqual(logo.size, (38, 38))


if __name__ == "__main__":
    unittest.main()
