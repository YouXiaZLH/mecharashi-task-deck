"""Memory Storm sweep-only automation."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from .capture import capture_client
from .resolution import active_profile
from .task_model import MEMORY_MODES
from .vision import MatchResult, Template, load_template, match_template
from .win32 import (
    click_client,
    drag_client,
    find_game_window,
    focus_window,
)

LOGGER = logging.getLogger("mecharashi.memory")

HOME_BATTLE_CENTER = (2295, 1190)
SWIPE_LEFT_START = (1950, 600)
SWIPE_LEFT_END = (500, 600)
CARD_CLICK_OFFSET_Y = -300

# Only the four outermost menu entries are used.  The two inner entries under
# 联军特训 (常规模式 / 无尽模式) are deliberately never clicked.
MODE_CLICK = {
    "union": (340, 210),
    "hunter": (340, 715),
    "legacy": (340, 875),
    "storm": (340, 1030),
}
MODE_TITLE_REGION = (1550, 180, 2300, 360)

# Shared "恢复能源" controls.  The left card is 道具兑换; the right card is
# 纯晶兑换 and must never be used as a fallback.
ENERGY_PROMPT_ITEM = (1050, 550)
ENERGY_PROMPT_USE = (1500, 977)
ENERGY_PROMPT_CANCEL = (1065, 975)


class MemoryStormError(RuntimeError):
    """Raised when the Memory Storm screen cannot be recognized safely."""


class MemoryStormStopped(RuntimeError):
    """Raised when stamina is insufficient and potion use is disabled."""


@dataclass(frozen=True)
class MemoryStormConfig:
    mode: str = "storm"
    count: int = 1
    use_stamina_potions: bool = False


class MemoryStormAutomation:
    def __init__(
        self,
        *,
        game_exe: str | Path,
        window_cfg: dict[str, Any],
        templates_dir: str | Path,
        boss_templates_dir: str | Path,
        memory_templates_dir: str | Path,
        debug_dir: str | Path | None = None,
    ) -> None:
        self.game_exe = Path(game_exe)
        self.title_contains = window_cfg.get("title_contains")
        self.class_name = window_cfg.get("class_name")
        self.templates_dir = Path(templates_dir)
        self.boss_templates_dir = Path(boss_templates_dir)
        self.memory_templates_dir = Path(memory_templates_dir)
        self.debug_dir = Path(debug_dir) if debug_dir else None
        self._hwnd: int | None = None
        self._templates: dict[str, Template] = {}
        self._mode_templates: dict[str, Template] = {}
        self._use_stamina_potions = False
        self._load_templates()

    # -- logging / templates ----------------------------------------------

    def _log(self, message: str, level: int = logging.INFO) -> None:
        LOGGER.log(level, message)

    def _load(self, directory: Path, filename: str, name: str) -> Template:
        template = load_template(directory / filename, name)
        if max(template.image.size) > 1000:
            raise MemoryStormError(f"模板尺寸异常: {filename}")
        return template

    def _load_templates(self) -> None:
        base = self.templates_dir
        boss = self.boss_templates_dir
        memory = self.memory_templates_dir
        self._templates = {
            "home_factory": self._load(base, "home_factory.png", "home_factory"),
            "home_battle_center": self._load(
                base, "home_battle_center.png", "home_battle_center"
            ),
            "expand_header": self._load(base, "expand_header.png", "expand_header"),
            "nav_battle_expand": self._load(
                boss, "nav_battle_expand.png", "nav_battle_expand"
            ),
            "energy_prompt_title": self._load(
                boss, "energy_prompt_title.png", "energy_prompt_title"
            ),
            "reward_header": self._load(
                boss, "reward_header.png", "reward_header"
            ),
            "home_icon": self._load(boss, "boss_home_icon.png", "home_icon"),
            "memory_header": self._load(
                memory, "memory_header.png", "memory_header"
            ),
            "card_memory_storm": self._load(
                memory, "card_memory_storm.png", "card_memory_storm"
            ),
            "sweep_button": self._load(
                memory, "sweep_button.png", "sweep_button"
            ),
            "reward_cancel": self._load(
                memory, "reward_cancel.png", "reward_cancel"
            ),
        }
        for mode in MEMORY_MODES:
            self._mode_templates[mode] = self._load(
                memory, f"mode_{mode}.png", mode
            )

    # -- window / image helpers -------------------------------------------

    def _find_window(self):
        window = find_game_window(
            self.game_exe,
            title_contains=self.title_contains,
            class_name=self.class_name,
        )
        if window is None:
            raise MemoryStormError("没有找到游戏窗口")
        self._hwnd = window.hwnd
        return window

    def _capture(self) -> Image.Image:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        try:
            return capture_client(self._hwnd, prefer="auto")
        except (OSError, RuntimeError) as exc:
            raise MemoryStormError(f"截取游戏画面失败: {exc}") from exc

    def _match(
        self,
        image: Image.Image,
        name: str,
        *,
        region: tuple[int, int, int, int] | None = None,
        threshold: float | None = None,
    ) -> tuple[MatchResult, bool]:
        template = self._templates.get(name) or self._mode_templates.get(name)
        if template is None:
            raise KeyError(name)
        result = match_template(image, template, scale=0.5, region=region)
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
        ok = click_client(self._hwnd, native_x, native_y, hold=0.02)
        if not ok:
            raise MemoryStormError(
                f"点击 ({x:.0f}, {y:.0f}) 失败：游戏窗口不在前台"
            )
        time.sleep(0.25)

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
            except MemoryStormError:
                time.sleep(interval)
                continue
            last = image
            if predicate(image):
                return image
            time.sleep(interval)
        if last is not None:
            path = self._save_debug(last, "memory-wait-timeout")
            suffix = f"（截图: {path}）" if path else ""
            raise MemoryStormError(f"等待“{description}”超时{suffix}")
        raise MemoryStormError(f"等待“{description}”超时")

    # -- page detection ----------------------------------------------------

    def _is_home(self, image: Image.Image) -> bool:
        _, factory = self._match(image, "home_factory", threshold=0.80)
        _, center = self._match(image, "home_battle_center", threshold=0.80)
        return factory and center

    def _wait_for_home(self, timeout: float = 20.0) -> Image.Image:
        return self._wait_for("主界面", self._is_home, timeout=timeout)

    def _is_memory_page(self, image: Image.Image) -> bool:
        return self._match(image, "memory_header")[1]

    def _wait_for_template(
        self, name: str, description: str, *, timeout: float = 12.0
    ) -> MatchResult:
        holder: dict[str, MatchResult] = {}

        def predicate(image: Image.Image) -> bool:
            result, ok = self._match(image, name)
            if ok:
                holder["match"] = result
            return ok

        self._wait_for(description, predicate, timeout=timeout)
        return holder["match"]

    # -- navigation --------------------------------------------------------

    def _go_to_expand(self) -> None:
        self._log("检查游戏是否在主界面...")
        self._wait_for_home(timeout=5.0)
        self._log("点击作战中心")
        self._click(*HOME_BATTLE_CENTER)
        try:
            tab = self._wait_for_template(
                "nav_battle_expand", "作战中心页面", timeout=10.0
            )
        except MemoryStormError:
            self._log("作战中心尚未打开，重试一次")
            self._click(*HOME_BATTLE_CENTER)
            tab = self._wait_for_template(
                "nav_battle_expand", "作战中心页面", timeout=12.0
            )
        self._click(tab.center_x, tab.center_y)
        self._wait_for_template("expand_header", "拓展委托页面", timeout=12.0)

    def _swipe_left(self) -> None:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        profile = active_profile()
        drag_client(
            self._hwnd,
            profile.to_native(*SWIPE_LEFT_START),
            profile.to_native(*SWIPE_LEFT_END),
            duration=0.5,
            hold=0.15,
            steps=20,
        )
        time.sleep(0.8)

    def _enter_memory_mode(self) -> None:
        for attempt in range(4):
            image = self._capture()
            card, ok = self._match(image, "card_memory_storm")
            if ok:
                self._log("点击记忆风暴")
                self._click(card.center_x, card.center_y + CARD_CLICK_OFFSET_Y)
                self._wait_for(
                    "记忆风暴页面",
                    self._is_memory_page,
                    timeout=12.0,
                )
                return
            if attempt < 3:
                self._log("向左滑动模式列表，寻找记忆风暴")
                self._swipe_left()
        image = self._capture()
        self._save_debug(image, "memory-card-not-found")
        raise MemoryStormError("没有在拓展委托列表中找到“记忆风暴”")

    def _mode_selected(self, image: Image.Image, mode: str) -> bool:
        if mode not in self._mode_templates:
            return False
        _, ok = self._match(
            image, mode, region=MODE_TITLE_REGION, threshold=0.86
        )
        return ok

    def _select_mode(self, mode: str) -> None:
        if mode not in MEMORY_MODES:
            raise MemoryStormError(f"未知的记忆风暴模式: {mode}")
        label = MEMORY_MODES[mode]["label"]
        image = self._capture()
        if not self._is_memory_page(image):
            self._save_debug(image, "memory-page-missing")
            raise MemoryStormError("当前不在记忆风暴页面")
        for _attempt in range(3):
            if self._mode_selected(image, mode):
                self._log(f"选择模式：{label}")
                return
            # Deliberately only the outer menu entry.  The inner
            # 常规模式 / 无尽模式 rows are never clicked.
            self._click(*MODE_CLICK[mode])
            time.sleep(0.7)
            image = self._capture()
        if self._mode_selected(image, mode):
            self._log(f"选择模式：{label}")
            return
        self._save_debug(image, "memory-mode-not-selected")
        raise MemoryStormError(f"未能选择记忆风暴模式“{label}”")

    def _click_sweep(self) -> None:
        image = self._capture()
        if not self._is_memory_page(image):
            self._save_debug(image, "memory-page-missing")
            raise MemoryStormError("当前不在记忆风暴页面")
        button, ok = self._match(image, "sweep_button", threshold=0.88)
        if not ok:
            self._save_debug(image, "memory-sweep-button-missing")
            raise MemoryStormError("没有找到记忆风暴的“扫荡”按钮")
        self._click(button.center_x, button.center_y)

    # -- stamina prompt ----------------------------------------------------

    def _energy_prompt_visible(self, image: Image.Image) -> bool:
        return self._match(image, "energy_prompt_title", threshold=0.86)[1]

    def _reward_visible(self, image: Image.Image) -> bool:
        return self._match(image, "reward_header", threshold=0.86)[1]

    def _handle_energy_prompt(self) -> None:
        if not self._use_stamina_potions:
            self._click(*ENERGY_PROMPT_CANCEL)
            time.sleep(0.5)
            raise MemoryStormStopped("体力不足，未启用使用体力药")
        self._log("体力不足，使用体力药（备用能源）")
        # Explicitly use the 道具兑换 card; never fall back to 纯晶兑换.
        self._click(*ENERGY_PROMPT_ITEM)
        time.sleep(0.3)
        self._click(*ENERGY_PROMPT_USE)
        time.sleep(1.0)
        self._wait_for(
            "体力恢复界面",
            self._energy_prompt_visible,
            timeout=4.0,
        )
        self._click(*ENERGY_PROMPT_CANCEL)
        time.sleep(0.4)
        self._wait_for(
            "关闭体力恢复界面",
            lambda img: not self._energy_prompt_visible(img),
            timeout=5.0,
        )

    # -- result overlay ----------------------------------------------------

    def _wait_for_sweep_outcome(self, *, timeout: float = 30.0) -> str:
        deadline = time.monotonic() + timeout
        last: Image.Image | None = None
        while time.monotonic() < deadline:
            try:
                image = self._capture()
            except MemoryStormError:
                time.sleep(0.25)
                continue
            last = image
            if self._energy_prompt_visible(image):
                return "energy"
            if self._reward_visible(image):
                return "reward"
            time.sleep(0.25)
        if last is not None:
            path = self._save_debug(last, "memory-sweep-timeout")
            suffix = f"（截图: {path}）" if path else ""
            raise MemoryStormError(f"等待扫荡结果超时{suffix}")
        raise MemoryStormError("等待扫荡结果超时")

    def _cancel_result(self) -> None:
        image = self._capture()
        if not self._reward_visible(image):
            self._save_debug(image, "memory-result-missing")
            raise MemoryStormError("等待扫荡结果时页面已经变化")
        cancel, ok = self._match(image, "reward_cancel", threshold=0.88)
        if not ok:
            self._save_debug(image, "memory-result-cancel-missing")
            raise MemoryStormError("没有找到扫荡结果界面的“取消”按钮")
        self._click(cancel.center_x, cancel.center_y)
        time.sleep(0.5)
        self._wait_for(
            "记忆风暴页面",
            lambda img: self._is_memory_page(img) and not self._reward_visible(img),
            timeout=8.0,
        )

    # -- returning home ----------------------------------------------------

    def _return_home(self) -> None:
        for _ in range(8):
            image = self._capture()
            if self._is_home(image):
                return
            if self._energy_prompt_visible(image):
                self._click(*ENERGY_PROMPT_CANCEL)
                time.sleep(0.5)
                continue
            if self._reward_visible(image):
                cancel, ok = self._match(image, "reward_cancel", threshold=0.88)
                if ok:
                    self._click(cancel.center_x, cancel.center_y)
                else:
                    self._save_debug(image, "memory-result-cancel-missing")
                    raise MemoryStormError("无法关闭记忆风暴结果界面")
                time.sleep(0.5)
                continue
            if self._is_memory_page(image):
                home_icon, ok = self._match(image, "home_icon")
                if not ok:
                    self._save_debug(image, "memory-home-icon-missing")
                    raise MemoryStormError("无法找到返回主界面的按钮")
                self._log("返回主界面")
                self._click(home_icon.center_x, home_icon.center_y)
                self._wait_for_home(timeout=15.0)
                return
            self._save_debug(image, "memory-return-home-unknown")
            raise MemoryStormError("返回主界面时遇到无法识别的界面")

    # -- main flow ----------------------------------------------------------

    def run(self, config: MemoryStormConfig) -> int:
        if config.count < 1:
            raise MemoryStormError("执行次数必须大于 0")
        if config.mode not in MEMORY_MODES:
            raise MemoryStormError(f"未知的记忆风暴模式: {config.mode}")

        self._find_window()
        assert self._hwnd is not None
        focus_window(self._hwnd, timeout=2.0)
        self._use_stamina_potions = bool(config.use_stamina_potions)

        self._go_to_expand()
        self._enter_memory_mode()
        self._select_mode(config.mode)

        completed = 0
        try:
            for index in range(1, config.count + 1):
                self._log(f"执行扫荡：{index}/{config.count}")
                while True:
                    self._click_sweep()
                    outcome = self._wait_for_sweep_outcome()
                    if outcome == "energy":
                        self._handle_energy_prompt()
                        # Refilling closes the prompt but does not start the
                        # sweep; click the white sweep button again.
                        continue
                    if outcome == "reward":
                        break
                completed = index
                self._log(f"扫荡完成：{completed}/{config.count}")
                self._cancel_result()

            self._return_home()
            self._log(f"记忆风暴扫荡结束，共完成 {completed} 次")
            return completed
        except MemoryStormStopped as exc:
            self._log(str(exc), logging.WARNING)
            self._return_home()
            self._log(
                f"记忆风暴扫荡提前结束，共完成 {completed}/{config.count} 次",
                logging.WARNING,
            )
            return completed
