"""Calibrate the game-client resolution profiles from real client screenshots.

Every screenshot taken here is the game's **client area only** (via
``capture_client``); no desktop, title bar or other window is captured.

For each configured resolution the tool:
1. resizes the game client area with Win32;
2. captures the current main-menu screenshot;
3. matches the home markers to solve the base->native coordinate affine;
4. writes the calibrated profile and a generated per-resolution template set.

Run it while the game is on the main menu.  The base resolution is restored at
the end.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PIL import Image

from mecharashi.capture import capture_client
from mecharashi.config import load_config
from mecharashi.resolution import (
    BASE_HEIGHT,
    BASE_WIDTH,
    RESOLUTION_KEYS,
    ResolutionProfile,
    default_profile,
    load_profiles,
    save_profiles,
    use_profile,
)
from mecharashi.vision import load_template, match_template
from mecharashi.win32 import (
    find_game_window,
    focus_window,
    get_client_size,
    set_client_size,
)

OUTPUT_DIR = PROJECT_ROOT / "docs" / "resolutions"
TEMPLATE_ROOT = PROJECT_ROOT / "templates"
ANCHOR_NAMES = ("home_settings", "home_battle_center")

# 16:9 pages use a slightly different UI scale from the 1.895 base layout.
# 1920x1080 holds the actual 16:9 training set; 1600x900 is derived from it.
# 1920x1013 has the same aspect ratio as the 2560x1351 base and uses the base
# templates scaled down.
TEMPLATE_SOURCES: dict[str, tuple[Path, float] | None] = {
    "2560x1351": None,
    "1920x1080": None,
    "1920x1013": (TEMPLATE_ROOT, 1.0),
    "1600x900": (
        TEMPLATE_ROOT / "resolutions" / "1920x1080",
        1080 / BASE_HEIGHT,
    ),
}


def _find_window():
    config = load_config(PROJECT_ROOT / "config.json")
    paths = config.section("paths")
    window_cfg = config.section("window").get("game", {})
    window = find_game_window(
        config.resolve_path(paths["client_exe"]),
        title_contains=window_cfg.get("title_contains"),
        class_name=window_cfg.get("class_name"),
    )
    if window is None:
        raise RuntimeError("没有找到游戏窗口；请先把游戏停在主界面")
    return window


def _save_screenshot(image: Image.Image, key: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{key}-home.jpg"
    image.save(path, quality=92)
    return path


def _capture_home(hwnd: int) -> Image.Image:
    focus_window(hwnd, timeout=2.0)
    time.sleep(0.4)
    return capture_client(hwnd, prefer="auto").convert("RGB")


def _scaled_template(name: str, icon_scale: float):
    template = load_template(TEMPLATE_ROOT / f"{name}.png", name=name)
    if abs(icon_scale - 1.0) < 1e-6:
        return template
    image = template.image.resize(
        (
            max(1, round(template.image.width * icon_scale)),
            max(1, round(template.image.height * icon_scale)),
        ),
        Image.Resampling.LANCZOS,
    )
    return replace(template, image=image)


def _match_anchor(
    image: Image.Image, name: str, icon_scale: float
) -> tuple[float, float, float]:
    # Work in native coordinates for calibration; the base profile is a no-op
    # mapping, so match_template returns the raw native match center.
    with use_profile("2560x1351"):
        result = match_template(
            image, _scaled_template(name, icon_scale), scale=0.5
        )
    return (result.center_x, result.center_y, result.score)


def _base_anchors(base_image: Image.Image) -> dict[str, tuple[float, float]]:
    anchors: dict[str, tuple[float, float]] = {}
    with use_profile("2560x1351"):
        for name in ANCHOR_NAMES:
            result = match_template(
                base_image,
                load_template(TEMPLATE_ROOT / f"{name}.png", name=name),
                scale=0.5,
            )
            if result.score < 0.86:
                raise RuntimeError(
                    f"基准主界面锚点 {name} 不匹配 (score={result.score:.3f})"
                )
            anchors[name] = (result.center_x, result.center_y)
    return anchors


def _calibrate_one(
    key: str,
    window,
    base_anchors: dict[str, tuple[float, float]],
) -> tuple[ResolutionProfile, dict[str, object]]:
    profile = default_profile(key)
    if key == "2560x1351":
        return profile, {}
    set_client_size(window.hwnd, profile.width, profile.height)
    size = get_client_size(window.hwnd)
    if size != (profile.width, profile.height):
        raise RuntimeError(
            f"窗口客户区设置失败: {size[0]}x{size[1]} != "
            f"{profile.width}x{profile.height}"
        )
    time.sleep(1.2)
    image = _capture_home(window.hwnd)
    icon_scale = profile.height / BASE_HEIGHT
    anchor_results: dict[str, dict[str, object]] = {}
    target_points: dict[str, tuple[float, float]] = {}
    for name in ANCHOR_NAMES:
        center_x, center_y, score = _match_anchor(image, name, icon_scale)
        anchor_results[name] = {
            "x": center_x,
            "y": center_y,
            "score": round(score, 4),
        }
        if score < 0.86:
            raise RuntimeError(
                f"{key}: 主界面锚点 {name} 不匹配 (score={score:.3f})"
            )
        target_points[name] = (center_x, center_y)

    (bx1, by1) = base_anchors[ANCHOR_NAMES[0]]
    (bx2, by2) = base_anchors[ANCHOR_NAMES[1]]
    (tx1, ty1) = target_points[ANCHOR_NAMES[0]]
    (tx2, ty2) = target_points[ANCHOR_NAMES[1]]
    x_scale = (tx2 - tx1) / (bx2 - bx1)
    x_offset = tx1 - x_scale * bx1
    y_scale = (ty2 - ty1) / (by2 - by1)
    y_offset = ty1 - y_scale * by1
    calibrated = replace(
        profile,
        x_scale=x_scale,
        x_offset=x_offset,
        y_scale=y_scale,
        y_offset=y_offset,
        icon_scale=icon_scale,
        calibrated=True,
    )
    screenshot = _save_screenshot(image, key)
    report = {
        "client_size": [profile.width, profile.height],
        "screenshot": str(screenshot.relative_to(PROJECT_ROOT)),
        "icon_scale": round(icon_scale, 6),
        "anchors": anchor_results,
        "x_scale": round(x_scale, 6),
        "x_offset": round(x_offset, 4),
        "y_scale": round(y_scale, 6),
        "y_offset": round(y_offset, 4),
    }
    return calibrated, report


def _generate_template_set(profile: ResolutionProfile) -> int:
    source_info = TEMPLATE_SOURCES.get(profile.key)
    if source_info is None:
        target = profile.template_root()
        if not target.is_dir():
            raise RuntimeError(
                f"缺少 {profile.key} 的已训练模板目录: {target}"
            )
        return 0
    source, source_icon_scale = source_info
    target = profile.template_root()
    target.mkdir(parents=True, exist_ok=True)
    scale = profile.icon_scale / source_icon_scale
    count = 0
    for path in sorted(source.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(source)
        if relative.parts and relative.parts[0] == "resolutions":
            continue
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            continue
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(path) as image:
            scaled = image.convert("RGB").resize(
                (
                    max(1, round(image.width * scale)),
                    max(1, round(image.height * scale)),
                ),
                Image.Resampling.LANCZOS,
            )
            scaled.save(destination)
        count += 1
    return count


def main() -> int:
    window = _find_window()
    base_profile = default_profile("2560x1351")
    original_size = get_client_size(window.hwnd)
    print(f"当前游戏客户区: {original_size[0]}x{original_size[1]}")
    print("校准期间请保持游戏在主界面，不要操作鼠标。")

    # Calibrate from the real base screenshot each time so the anchors follow
    # the current game UI instead of a fixed historical screenshot.
    try:
        set_client_size(window.hwnd, BASE_WIDTH, BASE_HEIGHT)
        time.sleep(1.0)
        base_image = _capture_home(window.hwnd)
        _save_screenshot(base_image, "2560x1351")
        base_anchors = _base_anchors(base_image)
        print("基准锚点:", base_anchors)

        profiles = load_profiles()
        profiles["2560x1351"] = base_profile
        report: dict[str, object] = {
            "base_anchors": {
                name: {"x": x, "y": y} for name, (x, y) in base_anchors.items()
            },
            "screenshots": "docs/resolutions/<resolution>-home.jpg (client area only)",
            "profiles": {},
        }
        for key in RESOLUTION_KEYS:
            if key == "2560x1351":
                continue
            print(f"校准 {key} ...")
            profile, profile_report = _calibrate_one(key, window, base_anchors)
            generated = _generate_template_set(profile)
            profiles[key] = profile
            profile_report["templates_generated"] = generated
            report["profiles"][key] = profile_report
            print(
                f"  {key}: x_scale={profile.x_scale:.4f}, "
                f"x_offset={profile.x_offset:.2f}, "
                f"y_scale={profile.y_scale:.4f}, "
                f"y_offset={profile.y_offset:.2f}, templates={generated}"
            )
        save_profiles(profiles)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUTPUT_DIR / "calibration.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    finally:
        try:
            set_client_size(window.hwnd, original_size[0], original_size[1])
        except Exception as exc:  # noqa: BLE001 - restore best effort
            print(f"恢复原始窗口大小失败: {exc}")
    print("校准完成；已写入 resolution_profiles.json 和 docs/resolutions。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
