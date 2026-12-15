"""Normalised cross-correlation template matching implemented with numpy.

No OpenCV dependency is needed.  A coarse search (default 0.5x) keeps a
2560x1440 frame fast enough to evaluate several templates per poll.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image

from .resolution import active_profile

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MatchResult:
    score: float
    x: float
    y: float
    width: float
    height: float
    scale: float

    @property
    def center_x(self) -> float:
        return self.x + self.width / 2.0

    @property
    def center_y(self) -> float:
        return self.y + self.height / 2.0

    @property
    def box(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.x + self.width, self.y + self.height)


@dataclass(frozen=True)
class Template:
    name: str
    image: Image.Image
    path: Path | None


def load_template(path: str | Path, name: str | None = None) -> Template:
    template_path = Path(path)
    if not template_path.is_file():
        raise FileNotFoundError(f"找不到模板文件: {template_path}")
    with Image.open(template_path) as image:
        rgb = image.convert("RGB")
        template = Template(name=name or template_path.stem, image=rgb, path=template_path)
    return template


def _to_gray_array(image: Image.Image, scale: float) -> np.ndarray:
    gray = image.convert("L")
    if abs(scale - 1.0) > 1e-6:
        width = max(1, int(round(gray.width * scale)))
        height = max(1, int(round(gray.height * scale)))
        gray = gray.resize((width, height), Image.Resampling.BILINEAR)
    return np.asarray(gray, dtype=np.float32)


def _template_arrays(template: Image.Image, scale: float) -> tuple[np.ndarray, float, float]:
    array = _to_gray_array(template, scale)
    mean = float(array.mean())
    centered = array - mean
    variance = float(np.sum(centered * centered))
    return centered, mean, variance


def _ncc_map(
    image: np.ndarray,
    centered_template: np.ndarray,
    template_energy: float,
    *,
    min_patch_std: float = 2.0,
) -> np.ndarray:
    """Return the NCC score for every valid top-left position.

    Nearly flat patches are masked to -1.  Their NCC is numerically unstable
    (0/0 with FFT round-off) and would otherwise produce huge false scores.
    """

    image_height, image_width = image.shape
    template_height, template_width = centered_template.shape
    if template_height > image_height or template_width > image_width:
        return np.empty((0, 0), dtype=np.float32)

    # Integral images for local sums and squared sums (denominator).
    padded = np.pad(image, ((1, 0), (1, 0)), mode="constant")
    integral = padded.cumsum(axis=0, dtype=np.float64).cumsum(axis=1, dtype=np.float64)
    integral_sq = (padded * padded).cumsum(axis=0, dtype=np.float64).cumsum(axis=1, dtype=np.float64)

    window = template_height * template_width
    local_sum = (
        integral[template_height:, template_width:]
        - integral[:-template_height, template_width:]
        - integral[template_height:, :-template_width]
        + integral[:-template_height, :-template_width]
    )
    local_sq = (
        integral_sq[template_height:, template_width:]
        - integral_sq[:-template_height, template_width:]
        - integral_sq[template_height:, :-template_width]
        + integral_sq[:-template_height, :-template_width]
    )
    local_variance = local_sq - (local_sum * local_sum) / float(window)
    np.maximum(local_variance, 0.0, out=local_variance)

    # Correlation == convolution with the vertically and horizontally flipped
    # zero-mean template, then take the valid region.
    padded_template = np.zeros_like(image, dtype=np.float32)
    padded_template[:template_height, :template_width] = centered_template[::-1, ::-1]
    spectrum_image = np.fft.rfft2(image)
    spectrum_template = np.fft.rfft2(padded_template)
    convolution = np.fft.irfft2(
        spectrum_image * spectrum_template, s=image.shape
    ).astype(np.float32, copy=False)
    numerator = convolution[
        template_height - 1 : image_height,
        template_width - 1 : image_width,
    ]

    minimum_variance = window * float(min_patch_std) * float(min_patch_std)
    valid = local_variance >= minimum_variance
    denominator = np.sqrt(np.maximum(local_variance, 0.0) * template_energy)
    denominator = np.maximum(denominator, 1.0)
    scores = numerator / denominator
    scores[~valid] = -1.0
    return scores


def match_template(
    image: Image.Image,
    template: Template,
    *,
    scale: float = 0.5,
    region: tuple[int, int, int, int] | None = None,
) -> MatchResult:
    """Find the best match and return it in *original image* coordinates.

    region is an optional full-resolution (left, top, right, bottom) search
    rectangle inside *image*.
    """

    if scale <= 0:
        raise ValueError("scale must be positive")
    profile = active_profile()
    search = image
    offset_x = 0
    offset_y = 0
    if region is not None:
        left, top, right, bottom = profile.region_to_native(region)
        left = max(0, int(round(left)))
        top = max(0, int(round(top)))
        right = min(image.width, int(round(right)))
        bottom = min(image.height, int(round(bottom)))
        if right <= left or bottom <= top:
            raise ValueError("empty search region")
        search = image.crop((left, top, right, bottom))
        offset_x, offset_y = left, top

    image_array = _to_gray_array(search, scale)
    centered_template, _template_mean, template_energy = _template_arrays(
        template.image, scale
    )
    if template_energy <= 1e-6:
        raise ValueError(f"template '{template.name}' has no visual variance")

    scores = _ncc_map(image_array, centered_template, template_energy)
    if scores.size == 0:
        # Template is larger than the captured frame.
        base_x, base_y = profile.to_base(offset_x, offset_y)
        return MatchResult(
            score=-1.0,
            x=float(base_x),
            y=float(base_y),
            width=float(template.image.width) / profile.x_scale,
            height=float(template.image.height) / profile.y_scale,
            scale=scale,
        )

    best_index = int(np.argmax(scores))
    row, column = np.unravel_index(best_index, scores.shape)
    score = float(scores[row, column])
    x = offset_x + column / scale
    y = offset_y + row / scale
    width = template.image.width
    height = template.image.height
    base_x, base_y = profile.to_base(x, y)
    return MatchResult(
        score=score,
        x=float(base_x),
        y=float(base_y),
        width=float(width) / profile.x_scale,
        height=float(height) / profile.y_scale,
        scale=scale,
    )


def detect_many(
    image: Image.Image,
    templates: Iterable[Template],
    *,
    scale: float = 0.5,
    regions: dict[str, tuple[int, int, int, int]] | None = None,
) -> dict[str, MatchResult]:
    results: dict[str, MatchResult] = {}
    region_map = regions or {}
    for template in templates:
        results[template.name] = match_template(
            image,
            template,
            scale=scale,
            region=region_map.get(template.name),
        )
    return results
