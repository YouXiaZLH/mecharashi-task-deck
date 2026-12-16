"""Screenshot-driven automation for Tactical Simulation auto-calculation.

Only the auto-calculation flow is automated:

    home -> 作战中心 -> 拓展委托 -> swipe -> 战术模拟
         -> 自动演算 -> chip type -> chip color -> 自动演算
         -> result -> repeat / back home

The executor never enters a stage battle.  It handles the same stamina and
ticket confirmation screens as the Boss Elimination sweep flow.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from .capture import capture_client
from .resolution import active_profile
from .task_model import TACTICAL_CHIP_COLORS, TACTICAL_CHIP_TYPES
from .vision import MatchResult, Template, load_template, match_template
from .win32 import click_client, drag_client, find_game_window, focus_window

LOGGER = logging.getLogger("mecharashi.tactical")

# Calibrated 2560x1351 client-area coordinates.
HOME_BATTLE_CENTER = (2295, 1190)
RESULT_DISMISS = (1250, 1310)
TICKET_PROMPT_CONFIRM = (1400, 900)
TICKET_PROMPT_CANCEL = (1052, 925)
ENERGY_PROMPT_ITEM = (1050, 550)
ENERGY_PROMPT_USE = (1494, 976)
ENERGY_PROMPT_CANCEL = (1065, 975)
SWIPE_LEFT_START = (1950, 600)
SWIPE_LEFT_END = (500, 600)
# The matched card template is the white title strip near the card bottom.
# Click higher in the card image, where the carousel reliably treats the click
# as selecting the mode.
CARD_CLICK_OFFSET_Y = -300

TYPE_TEMPLATE_NAMES = {
    "gamma_plus": "type_gamma_plus",
    "gamma": "type_gamma",
    "beta": "type_beta",
    "alpha": "type_alpha",
}
COLOR_TEMPLATE_NAMES = {
    "red": "color_red",
    "blue": "color_blue",
    "yellow": "color_yellow",
}


class TacticalSimError(RuntimeError):
    """Raised when the game does not look like a known tactical-sim state."""


class TacticalSimStopped(Exception):
    """Expected early stop because a resource option is not enabled."""


@dataclass(frozen=True)
class TacticalSimConfig:
    chip_type: str = "gamma_plus"
    chip_color: str = "red"
    count: int = 1
    use_tickets: bool = False
    use_stamina_potions: bool = False


class TacticalSimAutomation:
    def __init__(
        self,
        *,
        game_exe: str | Path,
        window_cfg: dict[str, Any],
        templates_dir: str | Path,
        boss_templates_dir: str | Path,
        tactical_templates_dir: str | Path,
        debug_dir: str | Path | None = None,
    ) -> None:
        self.game_exe = Path(game_exe)
        self.title_contains = window_cfg.get("title_contains")
        self.class_name = window_cfg.get("class_name")
        self.templates_dir = Path(templates_dir)
        self.boss_templates_dir = Path(boss_templates_dir)
        self.tactical_templates_dir = Path(tactical_templates_dir)
        self.debug_dir = Path(debug_dir) if debug_dir else None
        self._hwnd: int | None = None
        self._templates: dict[str, Template] = {}
        self._type_templates: dict[str, Template] = {}
        self._color_templates: dict[str, Template] = {}
        self._use_tickets = False
        self._use_stamina_potions = False
        self._load_templates()

    # -- logging / templates ----------------------------------------------

    def _log(self, message: str, level: int = logging.INFO) -> None:
        LOGGER.log(level, message)

    def _load(self, directory: Path, filename: str, name: str) -> Template:
        template = load_template(directory / filename, name)
        if max(template.image.size) > 1000:
            raise TacticalSimError(f"模板尺寸异常: {filename}")
        return template

    def _load_templates(self) -> None:
        base = self.templates_dir
        boss = self.boss_templates_dir
        tactic = self.tactical_templates_dir
        self._templates = {
            "home_settings": self._load(
                base, "home_settings.png", "home_settings"
            ),
            "home_battle_center": self._load(
                base, "home_battle_center.png", "home_battle_center"
            ),
            "expand_header": self._load(
                base, "expand_header.png", "expand_header"
            ),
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
            "card_tactical": self._load(tactic, "card_tactical.png", "card_tactical"),
            "auto_entry": self._load(tactic, "auto_entry.png", "auto_entry"),
            "auto_page_marker": self._load(
                tactic, "auto_page_marker.png", "auto_page_marker"
            ),
            "auto_confirm_enabled": self._load(
                tactic, "auto_confirm_enabled.png", "auto_confirm_enabled"
            ),
            "ticket_prompt_text": self._load(
                tactic, "ticket_prompt_text.png", "ticket_prompt_text"
            ),
        }
        for chip_type, template_name in TYPE_TEMPLATE_NAMES.items():
            self._type_templates[chip_type] = self._load(
                tactic, f"{template_name}.png", template_name
            )
        for chip_color, template_name in COLOR_TEMPLATE_NAMES.items():
            self._color_templates[chip_color] = self._load(
                tactic, f"{template_name}.png", template_name
            )

    # -- window / image helpers -------------------------------------------

    def _find_window(self):
        window = find_game_window(
            self.game_exe,
            title_contains=self.title_contains,
            class_name=self.class_name,
        )
        if window is None:
            raise TacticalSimError("没有找到游戏窗口")
        self._hwnd = window.hwnd
        return window

    def _capture(self) -> Image.Image:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        try:
            return capture_client(self._hwnd, prefer="auto")
        except (OSError, RuntimeError) as exc:
            raise TacticalSimError(f"截取游戏画面失败: {exc}") from exc

    def _match(
        self,
        image: Image.Image,
        name: str,
        *,
        region: tuple[int, int, int, int] | None = None,
        threshold: float | None = None,
    ) -> tuple[MatchResult, bool]:
        template = (
            self._templates.get(name)
            or self._type_templates.get(name)
            or self._color_templates.get(name)
        )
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

    def _click(self, x: float, y: float, *, hold: float = 0.08) -> None:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        native_x, native_y = active_profile().to_native(x, y)
        ok = click_client(self._hwnd, native_x, native_y, hold=hold)
        if not ok:
            raise TacticalSimError(f"点击 ({x:.0f}, {y:.0f}) 失败：游戏窗口不在前台")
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
            except TacticalSimError:
                time.sleep(interval)
                continue
            last = image
            if predicate(image):
                return image
            time.sleep(interval)
        if last is not None:
            path = self._save_debug(last, "tactical-wait-timeout")
            suffix = f"（截图: {path}）" if path else ""
            raise TacticalSimError(f"等待“{description}”超时{suffix}")
        raise TacticalSimError(f"等待“{description}”超时")

    # -- page detection ----------------------------------------------------

    def _is_home(self, image: Image.Image) -> bool:
        return self._match(image, "home_settings", threshold=0.86)[1]

    def _wait_for_home(self, timeout: float = 20.0) -> Image.Image:
        return self._wait_for("主界面", self._is_home, timeout=timeout)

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
        except TacticalSimError:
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

    def _enter_tactical_mode(self) -> None:
        for attempt in range(3):
            image = self._capture()
            if self._match(image, "auto_entry")[1]:
                return
            card, ok = self._match(image, "card_tactical")
            if ok:
                self._log("点击战术模拟")
                self._click(card.center_x, card.center_y + CARD_CLICK_OFFSET_Y)
                self._wait_for(
                    "战术模拟页面",
                    lambda img: self._match(img, "auto_entry")[1],
                    timeout=12.0,
                )
                return
            if attempt < 2:
                self._log("向左滑动模式列表，寻找战术模拟")
                self._swipe_left()
        image = self._capture()
        self._save_debug(image, "tactical-card-not-found")
        raise TacticalSimError("没有在拓展委托列表中找到“战术模拟”")

    def _open_auto_page(self) -> None:
        image = self._capture()
        entry, ok = self._match(image, "auto_entry")
        if not ok:
            raise TacticalSimError("战术模拟页面没有找到“自动演算”入口")
        self._log("打开自动演算")
        self._click(entry.center_x, entry.center_y)
        self._wait_for(
            "自动演算页面",
            lambda img: self._match(img, "auto_page_marker")[1],
            timeout=10.0,
        )

    def _select_chips(self, chip_type: str, chip_color: str) -> None:
        if chip_type not in TACTICAL_CHIP_TYPES:
            raise TacticalSimError(f"未知的芯片类型: {chip_type}")
        if chip_color not in TACTICAL_CHIP_COLORS:
            raise TacticalSimError(f"未知的芯片颜色: {chip_color}")
        image = self._capture()
        type_match, ok = self._match(image, chip_type)
        if not ok:
            self._save_debug(image, "tactical-chip-type-not-found")
            raise TacticalSimError("没有找到目标芯片类型")
        self._log(f"芯片选择1：{TACTICAL_CHIP_TYPES[chip_type]['label']}")
        self._click(type_match.center_x, type_match.center_y)

        try:
            self._wait_for(
                "芯片颜色列表",
                lambda img: self._match(img, chip_color)[1],
                timeout=6.0,
            )
        except TacticalSimError:
            image = self._capture()
            self._save_debug(image, "tactical-chip-colors-missing")
            raise TacticalSimError("选择芯片类型后没有出现颜色列表")

        image = self._capture()
        color_match, ok = self._match(image, chip_color)
        if not ok:
            raise TacticalSimError("没有找到目标芯片颜色")
        self._log(f"芯片选择2：{TACTICAL_CHIP_COLORS[chip_color]['label']}")
        self._click(color_match.center_x, color_match.center_y)

        try:
            self._wait_for(
                "自动演算按钮就绪",
                lambda img: self._match(img, "auto_confirm_enabled")[1],
                timeout=6.0,
            )
        except TacticalSimError:
            image = self._capture()
            self._save_debug(image, "tactical-auto-not-ready")
            raise TacticalSimError("选择芯片后自动演算按钮没有就绪")

    def _click_final_auto(self) -> None:
        image = self._capture()
        result, ok = self._match(image, "auto_confirm_enabled")
        if not ok:
            self._save_debug(image, "tactical-auto-button-missing")
            raise TacticalSimError("没有找到可用的“自动演算”按钮")
        self._click(result.center_x, result.center_y)

    def _wait_for_auto_ready(self) -> None:
        self._wait_for(
            "自动演算按钮就绪",
            lambda img: self._match(img, "auto_confirm_enabled")[1],
            timeout=8.0,
        )

    # -- confirmation prompts ---------------------------------------------

    def _energy_prompt_visible(self, image: Image.Image) -> bool:
        return self._match(image, "energy_prompt_title", threshold=0.86)[1]

    def _ticket_prompt_visible(self, image: Image.Image) -> bool:
        # The prompt text is "将消耗 [次数券] 1，是否进行自动演算？".
        # 16:9 templates can score just below 0.86 when the dimmed
        # background changes, so use a slightly lower but still distinctive
        # threshold.
        return self._match(image, "ticket_prompt_text", threshold=0.80)[1]

    def _reward_visible(self, image: Image.Image) -> bool:
        return self._match(image, "reward_header", threshold=0.86)[1]

    def _handle_energy_prompt(self) -> None:
        if not self._use_stamina_potions:
            self._click(*ENERGY_PROMPT_CANCEL)
            time.sleep(0.5)
            raise TacticalSimStopped("体力不足，未启用使用体力药")
        self._log("体力不足，使用体力药（备用能源）")
        # Explicitly use the 道具兑换 tab; never fall back to 纯晶兑换.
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

    def _handle_ticket_prompt(self) -> None:
        if not self._use_tickets:
            self._click(*TICKET_PROMPT_CANCEL)
            time.sleep(0.5)
            raise TacticalSimStopped("出现次数券确认框，未启用使用次数券")
        self._log("确认消耗次数券继续自动演算")
        # The confirmation button can ignore a click while the dialog is
        # still animating in.  The run can hit this at any attempt, so click
        # with a visible hold and retry until the prompt disappears.
        for attempt in range(1, 4):
            self._click(*TICKET_PROMPT_CONFIRM, hold=0.12)
            time.sleep(0.45)
            image = self._capture()
            if not self._ticket_prompt_visible(image):
                return
            self._log(
                f"次数券确认框仍未关闭，重试确认（{attempt}/3）",
                logging.WARNING,
            )
        raise TacticalSimError("次数券确认后提示框仍未关闭")

    def _wait_for_result(self, *, timeout: float = 30.0) -> Image.Image:
        deadline = time.monotonic() + timeout
        ticket_confirmed = False
        while time.monotonic() < deadline:
            image = self._capture()
            if self._energy_prompt_visible(image):
                self._handle_energy_prompt()
                if not ticket_confirmed:
                    # The refill screen was opened by the final auto click and
                    # the attempt did not continue after closing it.  Retry the
                    # same attempt with the replenished stamina.
                    self._wait_for_auto_ready()
                    self._click_final_auto()
                continue
            if self._ticket_prompt_visible(image):
                self._handle_ticket_prompt()
                ticket_confirmed = True
                continue
            if self._reward_visible(image):
                return image
            time.sleep(0.25)
        image = self._capture()
        self._save_debug(image, "tactical-result-timeout")
        raise TacticalSimError("点击“自动演算”后未识别到奖励界面")

    def _dismiss_result(self) -> None:
        image = self._capture()
        if not self._reward_visible(image):
            self._save_debug(image, "tactical-result-missing")
            raise TacticalSimError("等待自动演算结果时页面已经变化")
        self._click(*RESULT_DISMISS)
        time.sleep(0.5)
        self._wait_for(
            "自动演算页面",
            lambda img: self._match(img, "auto_page_marker")[1],
            timeout=8.0,
        )
        self._wait_for_auto_ready()

    # -- returning home ----------------------------------------------------

    def _return_home(self) -> None:
        image = self._capture()
        if self._is_home(image):
            return
        if self._reward_visible(image):
            self._click(*RESULT_DISMISS)
            time.sleep(0.5)
            image = self._capture()
        if self._energy_prompt_visible(image):
            self._click(*ENERGY_PROMPT_CANCEL)
            time.sleep(0.5)
            image = self._capture()
        if self._ticket_prompt_visible(image):
            self._click(*TICKET_PROMPT_CANCEL)
            time.sleep(0.5)
            image = self._capture()
        if self._is_home(image):
            return
        home_icon, ok = self._match(image, "home_icon")
        if not ok:
            self._save_debug(image, "tactical-home-icon-missing")
            raise TacticalSimError("无法找到返回主界面的按钮")
        self._log("返回主界面")
        self._click(home_icon.center_x, home_icon.center_y)
        self._wait_for_home(timeout=15.0)

    # -- main flow ----------------------------------------------------------

    def run(self, config: TacticalSimConfig) -> int:
        if config.count < 1:
            raise TacticalSimError("执行次数必须大于 0")
        if config.chip_type not in TACTICAL_CHIP_TYPES:
            raise TacticalSimError(f"未知的芯片类型: {config.chip_type}")
        if config.chip_color not in TACTICAL_CHIP_COLORS:
            raise TacticalSimError(f"未知的芯片颜色: {config.chip_color}")

        self._find_window()
        focus_window(self._hwnd, timeout=2.0)
        self._use_tickets = bool(config.use_tickets)
        self._use_stamina_potions = bool(config.use_stamina_potions)
        self._go_to_expand()
        self._enter_tactical_mode()
        self._open_auto_page()
        self._select_chips(config.chip_type, config.chip_color)

        completed = 0
        try:
            while completed < config.count:
                self._click_final_auto()
                self._log(f"执行自动演算：{completed + 1}/{config.count}")
                self._wait_for_result()
                self._dismiss_result()
                completed += 1
                self._log(f"自动演算完成：{completed}/{config.count}")
        except TacticalSimStopped as exc:
            self._log(str(exc), logging.WARNING)
            self._return_home()
            self._log(
                f"战术模拟自动演算提前结束，共完成 {completed}/{config.count} 次",
                logging.WARNING,
            )
            return completed

        self._return_home()
        self._log(f"战术模拟自动演算结束，共完成 {completed} 次")
        return completed
