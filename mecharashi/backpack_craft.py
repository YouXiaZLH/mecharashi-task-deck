"""Backpack crafting page navigation, verification and random-A crafting.

Navigation always re-acquires interactive controls from the live frame:
the home anchor is the settings gear, the bottom “车间” button, the workshop
card, material checkboxes, material-detail close triangles, the enabled
“制作” button and the “获得道具” header are all matched every time.

Only the random-A backpack is crafted.  The executor reads remaining material
counts from the material panel, fills the four slots from the highest counts,
clicks “制作”, handles the reward screen and repeats for the requested number
of crafts.  The game clears the four slots after each craft, so the executor
refills them before every craft.  Other backpacks remain verify-only.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

from .backpack_data import backpack_item
from .capture import capture_client
from .resolution import active_profile
from .vision import MatchResult, Template, load_template, match_template
from .win32 import (
    click_client,
    find_game_window,
    focus_window,
    scroll_client,
)

LOGGER = logging.getLogger("mecharashi.backpack")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKPACK_ASSET_ROOT = PROJECT_ROOT / "backpacks"

HOME_WORKSHOP = (1345, 1265)
WORKSHOP_CARD_CLICK = (1160, 650)
CATEGORY_HEADER = (250, 195)
LIST_POINTER = (300, 800)
CENTER_MODEL = (1200, 600)
TARGET_ICON_X = 170

# Top-left category menu rows, in the game's five-category order.
CATEGORY_MENU_Y = {
    "basic": 205,
    "enhance": 345,
    "interfere": 487,
    "composite": 629,
    "special": 768,
}

# The six visible item rows when the list is at the top.  The list scrolls
# exactly one row per three mouse-wheel notches.
LIST_ROW_Y = (310, 480, 650, 820, 990, 1160)
ROWS_PER_WHEEL = 3
VISIBLE_ROWS = 6

# Material-panel checkbox cells at the 2560x1351 calibration.  The items
# inside the cells can move or disappear; each cell is re-checked with the
# checkbox template on every capture.
MATERIAL_CELL_CENTERS = (
    (1992, 268),
    (2230, 268),
    (2467, 268),
    (1992, 506),
    (2230, 506),
    (2467, 506),
    (1992, 744),
    (2230, 744),
    (2467, 744),
    (1992, 982),
    (2230, 982),
    (2467, 982),
)
MATERIAL_CELL_RADIUS = 45
MATERIAL_RESULT_BLANK = (400, 700)


class BackpackCraftError(RuntimeError):
    """Raised when the backpack page cannot be handled safely."""


@dataclass(frozen=True)
class BackpackCraftConfig:
    category: str = "basic"
    target: str = "basic_random_a"
    count: int = 1
    craft: bool = True


class BackpackCraftAutomation:
    def __init__(
        self,
        *,
        game_exe: str | Path,
        window_cfg: dict,
        templates_dir: str | Path,
        boss_templates_dir: str | Path,
        backpack_templates_dir: str | Path,
        debug_dir: str | Path | None = None,
    ) -> None:
        self.game_exe = Path(game_exe)
        self.title_contains = window_cfg.get("title_contains")
        self.class_name = window_cfg.get("class_name")
        self.templates_dir = Path(templates_dir)
        self.boss_templates_dir = Path(boss_templates_dir)
        self.backpack_templates_dir = Path(backpack_templates_dir)
        self.debug_dir = Path(debug_dir) if debug_dir else None
        self._hwnd: int | None = None
        self._templates: dict[str, Template] = {}
        self._category_templates: dict[str, Template] = {}
        self._target_header_templates: dict[str, Template] = {}
        self._material_digits: dict[str, Image.Image] = {}
        self._target_category = "basic"
        self._load_templates()

    # -- templates / helpers ----------------------------------------------

    def _log(self, message: str, level: int = logging.INFO) -> None:
        LOGGER.log(level, message)

    def _load(
        self,
        directory: Path,
        filename: str,
        name: str,
    ) -> Template:
        template = load_template(directory / filename, name)
        if max(template.image.size) > 1200:
            raise BackpackCraftError(f"模板尺寸异常: {filename}")
        return template

    def _load_templates(self) -> None:
        base = self.templates_dir
        boss = self.boss_templates_dir
        backpack = self.backpack_templates_dir
        self._templates = {
            "home_settings": self._load(
                backpack, "home_settings.png", "home_settings"
            ),
            "home_workshop": self._load(
                backpack, "home_workshop.png", "home_workshop"
            ),
            "home_button": self._load(
                backpack, "home_button.png", "home_button"
            ),
            "workshop_card": self._load(
                backpack, "workshop_card.png", "workshop_card"
            ),
            "page_header": self._load(
                backpack, "page_header.png", "page_header"
            ),
            "material_checkbox": self._load(
                backpack, "material_checkbox.png", "material_checkbox"
            ),
            "material_close": self._load(
                backpack, "material_close.png", "material_close"
            ),
            "craft_button_enabled": self._load(
                backpack, "craft_button_enabled.png", "craft_button_enabled"
            ),
            "craft_result_header": self._load(
                backpack, "craft_result_header.png", "craft_result_header"
            ),
            "tutorial_ack": self._load(
                backpack, "tutorial_ack.png", "tutorial_ack"
            ),
        }
        for key in CATEGORY_MENU_Y:
            self._category_templates[key] = self._load(
                backpack, f"category_{key}.png", key
            )
        for digit in range(10):
            path = backpack / "digits" / f"{digit}.png"
            if path.is_file():
                self._material_digits[str(digit)] = Image.open(path).convert("L")

    def _target_header_template(self, target: str) -> Template:
        template_key = f"target_{target}"
        if template_key in self._target_header_templates:
            return self._target_header_templates[template_key]
        category, item, _index = backpack_item(
            self._target_category, target
        )
        del category
        path = BACKPACK_ASSET_ROOT / str(item["header_image"])
        template = load_template(path, f"target_{target}")
        profile = active_profile()
        if abs(profile.icon_scale - 1.0) > 1e-6:
            image = template.image.resize(
                (
                    max(1, round(template.image.width * profile.icon_scale)),
                    max(1, round(template.image.height * profile.icon_scale)),
                ),
                Image.Resampling.LANCZOS,
            )
            template = Template(
                name=template.name, image=image, path=template.path
            )
        self._target_header_templates[template_key] = template
        return template

    def _find_window(self):
        window = find_game_window(
            self.game_exe,
            title_contains=self.title_contains,
            class_name=self.class_name,
        )
        if window is None:
            raise BackpackCraftError("没有找到游戏窗口")
        self._hwnd = window.hwnd
        return window

    def _capture(self) -> Image.Image:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        try:
            return capture_client(self._hwnd, prefer="auto")
        except (OSError, RuntimeError) as exc:
            raise BackpackCraftError(f"截取游戏画面失败: {exc}") from exc

    def _match(
        self,
        image: Image.Image,
        name: str,
        *,
        region: tuple[int, int, int, int] | None = None,
        threshold: float | None = None,
        scale: float = 0.5,
    ) -> tuple[MatchResult, bool]:
        template = self._templates.get(name)
        if template is None:
            template = self._category_templates.get(name)
        if template is None:
            template = self._target_header_templates.get(name)
        if template is None:
            raise KeyError(name)
        result = match_template(image, template, scale=scale, region=region)
        required = threshold if threshold is not None else 0.86
        return result, result.score >= required

    def _save_debug(self, image: Image.Image, name: str) -> Path | None:
        if self.debug_dir is None:
            return None
        try:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
            path = self.debug_dir / f"{name}.png"
            image.save(path)
            return path
        except OSError:
            return None

    def _click(self, x: float, y: float) -> None:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        native_x, native_y = active_profile().to_native(x, y)
        # The workshop card and the backpack list need a visible press/hold;
        # a 20 ms click only highlights the card without entering it.
        ok = click_client(self._hwnd, native_x, native_y, hold=0.10)
        if not ok:
            raise BackpackCraftError(
                f"点击 ({x:.0f}, {y:.0f}) 失败：游戏窗口不在前台"
            )
        time.sleep(0.25)

    def _scroll(self, notches: int) -> None:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        native_x, native_y = active_profile().to_native(*LIST_POINTER)
        ok = scroll_client(
            self._hwnd,
            native_x,
            native_y,
            notches,
            interval=0.03,
        )
        if not ok:
            raise BackpackCraftError("滚动背包列表失败：游戏窗口不在前台")
        time.sleep(0.55)

    def _wait_for(
        self,
        description: str,
        predicate: Callable[[Image.Image], bool],
        *,
        timeout: float = 12.0,
        interval: float = 0.25,
    ) -> Image.Image:
        deadline = time.monotonic() + timeout
        last: Image.Image | None = None
        while time.monotonic() < deadline:
            try:
                image = self._capture()
            except BackpackCraftError:
                time.sleep(interval)
                continue
            last = image
            if predicate(image):
                return image
            time.sleep(interval)
        if last is not None:
            path = self._save_debug(last, "backpack-wait-timeout")
            suffix = f"（截图: {path}）" if path else ""
            raise BackpackCraftError(f"等待“{description}”超时{suffix}")
        raise BackpackCraftError(f"等待“{description}”超时")

    def _wait_for_template(
        self,
        name: str,
        description: str,
        *,
        timeout: float = 10.0,
        threshold: float | None = None,
        scale: float = 0.5,
        region: tuple[int, int, int, int] | None = None,
    ) -> MatchResult:
        holder: dict[str, MatchResult] = {}

        def predicate(image: Image.Image) -> bool:
            result, ok = self._match(
                image, name, threshold=threshold, scale=scale, region=region
            )
            if ok:
                holder["match"] = result
            return ok

        self._wait_for(description, predicate, timeout=timeout)
        return holder["match"]

    # -- page detection ----------------------------------------------------

    def _is_home(self, image: Image.Image) -> bool:
        # Use the settings gear as the home anchor.  The old “超级工厂”
        # sidebar marker and fixed bottom-nav coordinates are unreliable:
        # the home hero and the bottom navigation layout can change.
        return self._match(image, "home_settings", threshold=0.86)[1]

    def _wait_for_home(self, timeout: float = 15.0) -> Image.Image:
        return self._wait_for("主界面", self._is_home, timeout=timeout)

    def _is_workshop(self, image: Image.Image) -> bool:
        return self._match(image, "workshop_card", threshold=0.84)[1]

    def _is_backpack_page(self, image: Image.Image) -> bool:
        return self._match(image, "page_header", threshold=0.84)[1]

    def _category_selected(self, image: Image.Image, category: str) -> bool:
        if category not in self._category_templates:
            return False
        best_key = ""
        best_score = -1.0
        for key, template in self._category_templates.items():
            result = match_template(
                image,
                template,
                scale=0.5,
                region=(0, 80, 900, 300),
            )
            if result.score > best_score:
                best_score = result.score
                best_key = key
        return best_key == category and best_score >= 0.92

    # -- navigation --------------------------------------------------------

    def _go_to_backpack(self) -> None:
        self._log("检查游戏是否在主界面...")
        self._wait_for_home(timeout=5.0)
        workshop = self._wait_for_template(
            "home_workshop",
            "主界面车间按钮",
            timeout=6.0,
            threshold=0.80,
        )
        self._log("点击“车间”")
        self._click(workshop.center_x, workshop.center_y)
        self._wait_for(
            "车间页面",
            self._is_workshop,
            timeout=10.0,
        )
        # Let the card entrance animation settle; clicking during the
        # animation only highlights the card.
        time.sleep(1.0)
        card = self._wait_for_template(
            "workshop_card", "车间背包制作卡片", timeout=8.0
        )
        self._log("点击“背包制作”")
        # The card image sits above its title; the title template anchors the
        # click without relying on a fixed absolute button position.
        self._click(card.center_x, card.center_y - 320)
        self._wait_for(
            "背包制作页面",
            self._is_backpack_page,
            timeout=12.0,
        )

    def _select_category(self, category: str) -> None:
        if category not in CATEGORY_MENU_Y:
            raise BackpackCraftError(f"未知的背包分类: {category}")
        for attempt in range(3):
            self._scroll(-40)
            image = self._capture()
            if self._category_selected(image, category):
                self._log(f"当前分类已是 {category}")
                return
            self._click(*CATEGORY_HEADER)
            time.sleep(0.65)
            self._click(300, CATEGORY_MENU_Y[category])
            time.sleep(0.85)
            image = self._capture()
            if self._category_selected(image, category):
                self._log(f"选择分类：{category}")
                return
            time.sleep(0.4)
        self._save_debug(image, "backpack-category-not-selected")
        raise BackpackCraftError(f"未能选择背包分类: {category}")

    def _select_target(self, category: str, target: str) -> int:
        _category, item, index = backpack_item(category, target)
        del item
        self._scroll(-40)
        if index > 5:
            self._scroll(ROWS_PER_WHEEL * (index - 5))
        row = min(index, VISIBLE_ROWS - 1)
        # The 16:9 1600x900 layout moves the icon column to the right
        # relative to the calibrated base transform.  Use a native-equivalent
        # base x so the click still lands on the row icon.
        icon_x = (
            240 if active_profile().key == "1600x900" else TARGET_ICON_X
        )
        self._click(icon_x, LIST_ROW_Y[row])
        time.sleep(0.35)
        self._log(f"选择目标：{target}（列表序号 {index}）")
        return index

    def _open_detail(self, target: str) -> Image.Image:
        self._click(*CENTER_MODEL)
        self._wait_for(
            "背包详情",
            lambda image: self._match(
                image, f"target_{target}", threshold=0.80
            )[1],
            timeout=8.0,
        )
        image = self._capture()
        path = self._save_debug(image, f"backpack-{target}-detail")
        if path is not None:
            self._log(f"已保存详情截图: {path}")
        return image

    def _close_detail(self, target: str) -> None:
        from .win32 import user32

        user32.keybd_event(0x1B, 0, 0, 0)
        time.sleep(0.05)
        user32.keybd_event(0x1B, 0, 2, 0)
        time.sleep(0.35)
        self._wait_for(
            "关闭背包详情",
            lambda image: not self._match(
                image, f"target_{target}", threshold=0.80
            )[1],
            timeout=5.0,
        )

    def _return_home(self) -> None:
        for _ in range(8):
            if self._dismiss_tutorial_if_present():
                continue
            image = self._capture()
            if self._is_home(image):
                return
            home_icon, ok = self._match(
                image, "home_button", threshold=0.86
            )
            if not ok:
                self._save_debug(image, "backpack-return-home-unknown")
                raise BackpackCraftError("返回主界面时找不到主页按钮")
            self._log("返回上一级")
            self._click(home_icon.center_x, home_icon.center_y)
            time.sleep(1.0)
        if not self._is_home(self._capture()):
            raise BackpackCraftError("未能返回主界面")

    # -- random-A material selection / crafting ---------------------------

    def _classify_material_digit(self, glyph: Image.Image) -> str:
        if not self._material_digits:
            raise BackpackCraftError("缺少材料数量数字模板")
        best_digit = ""
        best_score = -1.0
        for digit, template in self._material_digits.items():
            resized = glyph.resize(template.size)
            g = np.asarray(resized, dtype=np.float32)
            t = np.asarray(template, dtype=np.float32)
            g = (g - g.mean()) / (g.std() + 1e-6)
            t = (t - t.mean()) / (t.std() + 1e-6)
            score = float((g * t).mean())
            if score > best_score:
                best_score = score
                best_digit = digit
        return best_digit if best_score >= 0.80 else ""

    def _read_material_count(
        self, image: Image.Image, center_x: float, center_y: float
    ) -> int | None:
        profile = active_profile()
        x0, y0 = profile.to_native(center_x - 80, center_y + 110)
        x1, y1 = profile.to_native(center_x + 40, center_y + 175)
        left, top = max(0, int(round(x0))), max(0, int(round(y0)))
        right, bottom = min(image.width, int(round(x1))), min(image.height, int(round(y1)))
        if right <= left or bottom <= top:
            return None
        crop = image.crop((left, top, right, bottom))
        gray = np.asarray(crop.convert("L"), dtype=np.float32)
        mask = gray > 150
        present = np.where(mask.any(axis=0))[0]
        if len(present) == 0:
            return None
        groups: list[tuple[int, int]] = []
        start = previous = int(present[0])
        for value in present[1:]:
            x = int(value)
            if x > previous + 1:
                groups.append((start, previous))
                start = x
            previous = x
        groups.append((start, previous))
        digits: list[str] = []
        for gx0, gx1 in groups:
            width = gx1 - gx0 + 1
            if width < 3 or width > 35:
                continue
            sub = mask[:, gx0 : gx1 + 1]
            rows = np.where(sub.any(axis=1))[0]
            if len(rows) == 0:
                continue
            height = int(rows[-1] - rows[0] + 1)
            if height < 20 or height > 55:
                continue
            glyph = crop.crop(
                (gx0, int(rows[0]), gx1 + 1, int(rows[-1]) + 1)
            ).convert("L")
            digit = self._classify_material_digit(glyph)
            if digit:
                digits.append(digit)
        if not digits:
            return None
        try:
            return int("".join(digits))
        except ValueError:
            return None

    def _material_cells(self, image: Image.Image) -> list[dict]:
        cells: list[dict] = []
        for index, (cx, cy) in enumerate(MATERIAL_CELL_CENTERS):
            result, ok = self._match(
                image,
                "material_checkbox",
                region=(
                    cx - MATERIAL_CELL_RADIUS,
                    cy - MATERIAL_CELL_RADIUS,
                    cx + MATERIAL_CELL_RADIUS,
                    cy + MATERIAL_CELL_RADIUS,
                ),
                threshold=0.75,
                scale=1.0,
            )
            if not ok:
                continue
            count = self._read_material_count(
                image, result.center_x, result.center_y
            )
            if count is None or count <= 0:
                continue
            cells.append(
                {
                    "index": index,
                    "row": index // 3,
                    "col": index % 3,
                    "count": count,
                    "x": result.center_x,
                    "y": result.center_y,
                }
            )
        return cells

    def _fill_materials(self) -> list[int]:
        selected: list[int] = []
        for _slot in range(4):
            self._dismiss_tutorial_if_present()
            image = self._capture()
            cells = self._material_cells(image)
            if not cells:
                break
            best = sorted(
                cells, key=lambda cell: (-cell["count"], cell["row"], cell["col"])
            )[0]
            self._log(
                f"选择材料：第 {best['row'] + 1} 行第 {best['col'] + 1} 列，"
                f"剩余 {best['count']}"
            )
            self._click(best["x"], best["y"])
            self._settle_material_selection()
            selected.append(best["count"])
        return selected

    def _dismiss_tutorial_if_present(self) -> bool:
        image = self._capture()
        result, ok = self._match(
            image, "tutorial_ack", threshold=0.94, scale=1.0
        )
        if not ok:
            return False
        self._log("关闭背包制作教学提示")
        self._click(result.center_x, result.center_y)
        time.sleep(0.8)
        return True

    def _settle_material_selection(self) -> None:
        """Close the material detail, or acknowledge a first-time hint.

        Clicking a material can either open its detail (normal case) or raise
        the one-time crafting tutorial.  The hint must be acknowledged, and in
        that case the material detail may not be shown at all.
        """

        deadline = time.monotonic() + 7.0
        ack_clicked_at: float | None = None
        while time.monotonic() < deadline:
            image = self._capture()
            ack, ack_ok = self._match(
                image, "tutorial_ack", threshold=0.94, scale=1.0
            )
            if ack_ok:
                self._log("关闭背包制作教学提示")
                self._click(ack.center_x, ack.center_y)
                ack_clicked_at = time.monotonic()
                time.sleep(0.4)
                continue
            close, close_ok = self._match(
                image,
                "material_close",
                region=(1400, 80, 2560, 800),
                threshold=0.94,
                scale=1.0,
            )
            if close_ok:
                self._click(close.center_x, close.center_y)
                time.sleep(0.35)
                return
            if ack_clicked_at is not None and time.monotonic() - ack_clicked_at > 1.2:
                return
            time.sleep(0.2)
        # No detail and no hint: the material may already be selected.

    def _craft_once(self) -> bool:
        button = self._wait_for_template(
            "craft_button_enabled",
            "可用的“制作”按钮",
            threshold=0.84,
            scale=1.0,
        )
        self._click(button.center_x, button.center_y)
        self._wait_for_template(
            "craft_result_header",
            "“获得道具”界面",
            threshold=0.78,
            timeout=15.0,
        )
        # The result screen ignores the bottom hint itself and clicking the
        # reward icon opens its detail.  Click a blank area to continue, but
        # retry because a very early click is ignored while the result in
        # still animating in.
        time.sleep(0.8)
        for _attempt in range(8):
            self._click(*MATERIAL_RESULT_BLANK)
            time.sleep(0.55)
            image = self._capture()
            if not self._match(
                image, "craft_result_header", threshold=0.84
            )[1]:
                return True
        image = self._capture()
        self._save_debug(image, "backpack-result-stuck")
        raise BackpackCraftError("“获得道具”界面未能关闭")

    def _craft_random_a(self, config: BackpackCraftConfig) -> int:
        completed = 0
        for attempt in range(1, int(config.count) + 1):
            selected = self._fill_materials()
            if len(selected) < 4:
                self._log(
                    f"可用材料不足 4 种，停止制作（已完成 {completed} 次）",
                    logging.WARNING,
                )
                break
            if not self._craft_once():
                break
            completed = attempt
            self._log(
                f"随机A级背包制作完成 {attempt}/{config.count}，"
                f"材料初始剩余 {selected}"
            )
        return completed

    # -- main flow ---------------------------------------------------------

    def run(self, config: BackpackCraftConfig) -> int:
        if not 1 <= int(config.count) <= 999:
            raise BackpackCraftError("次数必须是 1-999")
        if config.category not in CATEGORY_MENU_Y:
            raise BackpackCraftError(f"未知的背包分类: {config.category}")
        _category, item, index = backpack_item(config.category, config.target)
        if index < 0:
            raise BackpackCraftError("目标不在分类列表中")
        self._target_category = config.category
        self._target_header_templates.pop(f"target_{config.target}", None)

        self._find_window()
        assert self._hwnd is not None
        focus_window(self._hwnd, timeout=2.0)
        self._target_header_template(config.target)

        self._go_to_backpack()
        self._select_category(config.category)

        if config.craft and config.target == "basic_random_a":
            self._select_target(config.category, config.target)
            completed = self._craft_random_a(config)
            self._return_home()
            self._log(
                f"随机A级背包制作结束，共完成 {completed} 次，"
                "每次制作前自动重新填满 4 个材料格。"
            )
            return completed

        completed = 0
        for attempt in range(1, int(config.count) + 1):
            self._select_target(config.category, config.target)
            self._open_detail(config.target)
            self._log(
                f"打开详情：{item['list_name']} "
                f"({attempt}/{config.count})"
            )
            self._close_detail(config.target)
            completed = attempt

        self._return_home()
        self._log(
            f"背包详情校验完成，共打开 {completed} 次；未点击“制作”。"
        )
        return completed
