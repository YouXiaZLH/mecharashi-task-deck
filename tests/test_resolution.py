from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import run as login_entry
import task_runner
from mecharashi.resolution import (
    BASE_HEIGHT,
    BASE_WIDTH,
    RESOLUTION_KEYS,
    active_profile,
    all_profiles,
    get_profile,
    use_profile,
    set_active_profile,
)
from mecharashi.task_model import GuiState
from mecharashi.vision import Template, match_template


class ResolutionProfileTests(unittest.TestCase):
    def test_supported_resolutions(self) -> None:
        self.assertEqual(
            RESOLUTION_KEYS,
            ("2560x1351", "1920x1080", "1920x1013", "1600x900"),
        )
        self.assertNotIn("2560x1440", RESOLUTION_KEYS)

    def test_all_profiles_are_calibrated(self) -> None:
        profiles = all_profiles()
        self.assertEqual(set(profiles), set(RESOLUTION_KEYS))
        for key, profile in profiles.items():
            self.assertTrue(profile.calibrated, key)
            self.assertEqual(profile.key, key)
            self.assertGreater(profile.icon_scale, 0)

    def test_base_profile_is_identity(self) -> None:
        profile = get_profile("2560x1351")
        self.assertEqual(profile.size, (BASE_WIDTH, BASE_HEIGHT))
        self.assertEqual(profile.to_native(123, 456), (123, 456))
        self.assertEqual(profile.to_base(789, 321), (789, 321))

    def test_coordinate_mapping_roundtrip(self) -> None:
        for key in RESOLUTION_KEYS:
            profile = get_profile(key)
            native = profile.to_native(1280.5, 777.25)
            base = profile.to_base(*native)
            self.assertAlmostEqual(base[0], 1280.5, places=5)
            self.assertAlmostEqual(base[1], 777.25, places=5)
            region = profile.region_to_native((10, 20, 30, 40))
            restored = profile.region_to_base(region)
            for left, right in zip((10, 20, 30, 40), restored):
                self.assertAlmostEqual(left, right, places=5)

    def test_vision_returns_base_coordinates(self) -> None:
        rng = np.random.default_rng(7)
        image_array = rng.integers(20, 235, (1080, 1920, 3), dtype=np.uint8)
        image = Image.fromarray(image_array, mode="RGB")
        patch = Image.fromarray(
            np.asarray(image)[200:280, 300:400].copy(), mode="RGB"
        )
        with use_profile("1920x1080"):
            profile = active_profile()
            result = match_template(image, Template("patch", patch, None))
            native_x, native_y = profile.to_native(
                result.center_x, result.center_y
            )
        self.assertGreater(result.score, 0.9)
        self.assertAlmostEqual(native_x, 350.0, delta=2.0)
        self.assertAlmostEqual(native_y, 240.0, delta=2.0)

    def test_trained_template_directories_exist(self) -> None:
        base_root = Path(__file__).resolve().parent.parent
        for key in RESOLUTION_KEYS[1:]:
            root = base_root / "templates" / "resolutions" / key
            self.assertTrue(
                (root / "expand_header.png").is_file(),
                f"{key} 缺少 16:9 校准模板",
            )
            self.assertTrue(
                (root / "boss_raid" / "stage_01.png").is_file(),
                f"{key} 缺少关卡模板",
            )
        # 16:9 templates were retrained from the actual 1920x1080 client UI.
        with Image.open(
            base_root / "templates" / "resolutions" / "1920x1080" / "expand_header.png"
        ) as header:
            header_size = header.size
        with Image.open(
            base_root / "templates" / "resolutions" / "1600x900" / "expand_header.png"
        ) as relative:
            relative_size = relative.size
        self.assertEqual(header_size, (680, 100))
        self.assertEqual(relative_size, (567, 83))

    def test_gui_state_resolution_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gui_state.json"
            state = GuiState(path)
            state.resolution = "1920x1080"
            state.resolution_enabled = False
            state.save()
            loaded = GuiState(path)
            payload = loaded.queue_payload()
        self.assertEqual(loaded.resolution, "1920x1080")
        self.assertFalse(loaded.resolution_enabled)
        self.assertEqual(payload["resolution"], "1920x1080")
        self.assertFalse(payload["resolution_enabled"])

    def test_run_cli_resolution_options(self) -> None:
        args = login_entry.parse_args(
            ["--resolution", "1600x900", "--resize", "--no-launch"]
        )
        self.assertEqual(args.resolution, "1600x900")
        self.assertTrue(args.resize)
        self.assertTrue(args.no_launch)
        default = login_entry.parse_args([])
        self.assertEqual(default.resolution, "2560x1351")
        self.assertFalse(default.resize)

    def test_disabled_resolution_uses_base_profile(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            queue = Path(directory) / "queue.json"
            queue.write_text(
                '{"resolution": "1600x900", "resolution_enabled": false, "tasks": []}',
                encoding="utf-8",
            )
            try:
                code = task_runner.main(["--queue", str(queue)])
                active = active_profile().key
            finally:
                set_active_profile("2560x1351")
        self.assertEqual(code, 0)
        self.assertEqual(active, "2560x1351")


if __name__ == "__main__":
    unittest.main()
