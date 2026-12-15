from __future__ import annotations

import unittest

import numpy as np
from PIL import Image

from mecharashi.vision import Template, match_template


class TemplateMatchTests(unittest.TestCase):
    def test_finds_exact_crop(self) -> None:
        rng = np.random.default_rng(0)
        pixels = rng.integers(0, 256, size=(120, 180), dtype=np.uint8)
        image = Image.fromarray(pixels, mode="L").convert("RGB")
        crop = image.crop((70, 40, 115, 70))
        template = Template(name="crop", image=crop, path=None)

        for scale, minimum_score in ((1.0, 0.999), (0.5, 0.90)):
            with self.subTest(scale=scale):
                result = match_template(image, template, scale=scale)
                self.assertGreater(result.score, minimum_score)
                self.assertAlmostEqual(result.x, 70, delta=2)
                self.assertAlmostEqual(result.y, 40, delta=2)

    def test_flat_patch_does_not_produce_fake_match(self) -> None:
        rng = np.random.default_rng(1)
        pixels = rng.integers(0, 256, size=(60, 60), dtype=np.uint8)
        template = Template(
            name="texture",
            image=Image.fromarray(pixels, mode="L").convert("RGB"),
            path=None,
        )
        flat = Image.new("RGB", (200, 150), (30, 30, 30))

        result = match_template(flat, template, scale=0.5)

        self.assertEqual(result.score, -1.0)

    def test_missing_template_is_not_accepted(self) -> None:
        dots = Image.new("RGB", (300, 200), (0, 0, 0))
        pixels = dots.load()
        for x in range(50, 100, 4):
            for y in range(50, 90, 4):
                pixels[x, y] = (255, 255, 255)
        template = Template(name="dots", image=dots.crop((50, 50, 100, 90)), path=None)
        other = Image.new("RGB", (300, 200), (12, 34, 56))

        result = match_template(other, template, scale=0.5)

        self.assertLess(result.score, 0.8)


if __name__ == "__main__":
    unittest.main()
