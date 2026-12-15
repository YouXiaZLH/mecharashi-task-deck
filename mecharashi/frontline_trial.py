"""Frontline Trial sweep-only automation."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from .capture import capture_client
from .resolution import BASE_HEIGHT, active_profile
from .task_model import (
    FRONTIER_CATEGORIES,
    FRONTIER_SWEEP_CONTENTS,
    FRONTIER_STAGES,
)
from .vision import MatchResult, Template, load_template, match_template
from .win32 import (
    click_client,
    drag_client,
    find_game_window,
    focus_window,
    scroll_client,
)

LOGGER = logging.getLogger("mecharashi.frontline")

HOME_BATTLE_CENTER = (2295, 1190)
SWIPE_LEFT_START = (1950, 600)
SWIPE_LEFT_END = (500, 600)
CARD_CLICK_OFFSET_Y = -300

# Left-hand album photos: the active category is the brighter photo.
CATEGORY_CLICK = {
    "component": (550, 500),
    "base": (550, 930),
}

# The list is on the right side of the Frontline Trial page.
LIST_POINTER = (1700, 700)
STAGE_TITLE_BUTTON_OFFSET_Y = 150
ROW_BUTTON_REGION_X = (1700, 2110)

# The four sweep-content columns in the "选择扫荡内容" modal.
CONTENT_BUTTON_X = {
    "comprehensive": 529,
    "light": 1029,
    "medium": 1529,
    "heavy": 2029,
}
CONTENT_BUTTON_Y = 958
CONTENT_CLOSE = (2345, 255)

# Result overlay and its buttons.
RESULT_CANCEL = (975, 931)

# Shared energy-prompt controls.  Deliberately never falls back to 纯晶兑换.
ENERGY_PROMPT_ITEM = (1050, 550)
ENERGY_PROMPT_USE = (1494, 976)
ENERGY_PROMPT_CANCEL = (1065, 975)
TICKET_PROMPT_CONFIRM = (1400, 900)
TICKET_PROMPT_CANCEL = (1052, 925)

STAGE_TEMPLATES = {stage_id: f"stage_{stage_id}.png" for stage_id in FRONTIER_STAGES}


class FrontlineTrialError(RuntimeError):
    """Raised when the Frontline Trial screen cannot be recognized safely."""


class FrontlineTrialStopped(RuntimeError):
    """Raised when a prompt says it is not allowed to consume a resource."""


@dataclass(frozen=True)
class FrontlineTrialConfig:
    category: str = "component"
    stage: str = "chase_retreat"
    sweep_content: str = "comprehensive"
    count: int = 1
    use_tickets: bool = False
    use_stamina_potions: bool = False


class FrontlineTrialAutomation:
    def __init__(
        self,
        *,
        game_exe: str | Path,
        window_cfg: dict[str, Any],
        templates_dir: str | Path,
        boss_templates_dir: str | Path,
        frontline_templates_dir: str | Path,
        debug_dir: str | Path | None = None,
    ) -> None:
        self.game_exe = Path(game_exe)
        self.title_contains = window_cfg.get("title_contains")
        self.class_name = window_cfg.get("class_name")
        self.templates_dir = Path(templates_dir)
        self.boss_templates_dir = Path(boss_templates_dir)
        self.frontline_templates_dir = Path(frontline_templates_dir)
        self.debug_dir = Path(debug_dir) if debug_dir else None
        self._hwnd: int | None = None
        self._templates: dict[str, Template] = {}
        self._stage_templates: dict[str, Template] = {}
        self._use_tickets = False
        self._use_stamina_potions = False
        self._load_templates()

    # -- logging / templates ----------------------------------------------

    def _log(self, message: str, level: int = logging.INFO) -> None:
        LOGGER.log(level, message)

    def _load(self, directory: Path, filename: str, name: str) -> Template:
        template = load_template(directory / filename, name)
        if max(template.image.size) > 1000:
            raise FrontlineTrialError(f"模板尺寸异常: {filename}")
        return template

    def _load_templates(self) -> None:
        base = self.templates_dir
        boss = self.boss_templates_dir
        front = self.frontline_templates_dir
        self._templates = {
            "home_factory": self._load(base, "home_factory.png", "home_factory"),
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
            "boss_ticket_prompt_text": self._load(
                boss, "ticket_prompt_text.png", "boss_ticket_prompt_text"
            ),
            "frontline_header": self._load(
                front, "frontline_header.png", "frontline_header"
            ),
            "card_frontline": self._load(
                front, "card_frontline.png", "card_frontline"
            ),
            "sweep_content_title": self._load(
                front, "sweep_content_title.png", "sweep_content_title"
            ),
            "content_locked": self._load(
                front, "content_locked.png", "content_locked"
            ),
            "row_sweep_button": self._load(
                front, "row_sweep_button.png", "row_sweep_button"
            ),
            "reward_cancel": self._load(
                front, "reward_cancel.png", "reward_cancel"
            ),
            "ticket_prompt_sweep": self._load(
                front, "ticket_prompt_sweep.png", "ticket_prompt_sweep"
            ),
        }
        for stage_id, filename in STAGE_TEMPLATES.items():
            self._stage_templates[stage_id] = self._load(
                front, filename, stage_id
            )

    # -- window / image helpers -------------------------------------------

    def _find_window(self):
        window = find_game_window(
            self.game_exe,
            title_contains=self.title_contains,
            class_name=self.class_name,
        )
        if window is None:
            raise FrontlineTrialError("没有找到游戏窗口")
        self._hwnd = window.hwnd
        return window

    def _capture(self) -> Image.Image:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        try:
            return capture_client(self._hwnd, prefer="auto")
        except (OSError, RuntimeError) as exc:
            raise FrontlineTrialError(f"截取游戏画面失败: {exc}") from exc

    def _match(
        self,
        image: Image.Image,
        name: str,
        *,
        region: tuple[int, int, int, int] | None = None,
        threshold: float | None = None,
    ) -> tuple[MatchResult, bool]:
        template = self._templates.get(name) or self._stage_templates.get(name)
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
            raise FrontlineTrialError(
                f"点击 ({x:.0f}, {y:.0f}) 失败：游戏窗口不在前台"
            )
        time.sleep(0.25)

    def _scroll(self, notches: int, *, interval: float = 0.06) -> None:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        native_x, native_y = active_profile().to_native(*LIST_POINTER)
        ok = scroll_client(
            self._hwnd,
            native_x,
            native_y,
            notches,
            interval=interval,
        )
        if not ok:
            raise FrontlineTrialError("滚动关卡列表失败：游戏窗口不在前台")
        time.sleep(0.35)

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
            except FrontlineTrialError:
                time.sleep(interval)
                continue
            last = image
            if predicate(image):
                return image
            time.sleep(interval)
        if last is not None:
            path = self._save_debug(last, "frontline-wait-timeout")
            suffix = f"（截图: {path}）" if path else ""
            raise FrontlineTrialError(f"等待“{description}”超时{suffix}")
        raise FrontlineTrialError(f"等待“{description}”超时")

    # -- page detection ----------------------------------------------------

    def _is_home(self, image: Image.Image) -> bool:
        _, factory = self._match(image, "home_factory", threshold=0.80)
        _, center = self._match(image, "home_battle_center", threshold=0.80)
        return factory and center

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

    def _is_frontline_page(self, image: Image.Image) -> bool:
        return self._match(image, "frontline_header")[1]

    def _is_content_modal(self, image: Image.Image) -> bool:
        return self._match(image, "sweep_content_title")[1]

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
        except FrontlineTrialError:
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

    def _enter_frontline_mode(self) -> None:
        for attempt in range(4):
            image = self._capture()
            card, ok = self._match(image, "card_frontline")
            if ok:
                self._log("点击前线试炼")
                self._click(card.center_x, card.center_y + CARD_CLICK_OFFSET_Y)
                self._wait_for(
                    "前线试炼页面",
                    self._is_frontline_page,
                    timeout=12.0,
                )
                return
            if attempt < 3:
                self._log("向左滑动模式列表，寻找前线试炼")
                self._swipe_left()
        image = self._capture()
        self._save_debug(image, "frontline-card-not-found")
        raise FrontlineTrialError("没有在拓展委托列表中找到“前线试炼”")

    def _ensure_category(self, category: str) -> None:
        if category not in FRONTIER_CATEGORIES:
            raise FrontlineTrialError(f"未知的前线试炼类别: {category}")
        first_stage = FRONTIER_CATEGORIES[category]["stages"][0]
        last_image: Image.Image | None = None
        # Give the newly opened panel a moment to become interactive before the
        # first category click.
        time.sleep(0.5)
        for _attempt in range(2):
            self._log(f"切换类别：{FRONTIER_CATEGORIES[category]['label']}")
            self._click(*CATEGORY_CLICK[category])
            time.sleep(0.7)
            # Long enough to return to the top even if the game restored the
            # list at its previous bottom position.
            self._scroll(-60, interval=0.04)
            image = self._capture()
            last_image = image
            if self._match(image, first_stage)[1]:
                return
        if last_image is not None:
            self._save_debug(last_image, "frontline-category-not-selected")
        raise FrontlineTrialError(
            f"未能切换到“{FRONTIER_CATEGORIES[category]['label']}”类别"
        )

    def _find_stage_button(self, stage: str) -> MatchResult:
        if stage not in FRONTIER_STAGES:
            raise FrontlineTrialError(f"未知的前线试炼关卡: {stage}")
        image = self._capture()
        if not self._match(image, "frontline_header")[1]:
            self._save_debug(image, "frontline-page-missing")
            raise FrontlineTrialError("当前不在前线试炼页面")

        # We already scrolled to the top in _ensure_category.  Move down in
        # small steps and require both the target title and its own sweep
        # button before clicking.
        for _step in range(40):
            image = self._capture()
            title_match, title_ok = self._match(image, stage)
            if title_ok and 150 <= title_match.center_y <= 1100:
                region_top = int(max(0, title_match.center_y + 70))
                region_bottom = int(min(BASE_HEIGHT, title_match.center_y + 260))
                if region_bottom - region_top >= 40:
                    button, button_ok = self._match(
                        image,
                        "row_sweep_button",
                        region=(
                            ROW_BUTTON_REGION_X[0],
                            region_top,
                            ROW_BUTTON_REGION_X[1],
                            region_bottom,
                        ),
                        threshold=0.88,
                    )
                    if button_ok:
                        self._log(
                            "选择关卡："
                            + FRONTIER_STAGES[stage]["label"]
                        )
                        return button
            self._scroll(4, interval=0.05)

        image = self._capture()
        self._save_debug(image, "frontline-stage-not-found")
        raise FrontlineTrialError(
            f"没有在 {FRONTIER_CATEGORIES[self._selected_category]['label']} 列表中找到关卡“{FRONTIER_STAGES[stage]['label']}”"
        )

    def _open_stage_sweep(self, button: MatchResult) -> None:
        self._click(button.center_x, button.center_y)
        try:
            self._wait_for(
                "选择扫荡内容界面",
                self._is_content_modal,
                timeout=10.0,
            )
        except FrontlineTrialError:
            image = self._capture()
            self._save_debug(image, "frontline-content-modal-missing")
            raise FrontlineTrialError("点击“扫荡”后没有出现“选择扫荡内容”界面")

    # -- resource prompts --------------------------------------------------

    def _energy_prompt_visible(self, image: Image.Image) -> bool:
        return self._match(image, "energy_prompt_title", threshold=0.86)[1]

    def _ticket_prompt_visible(self, image: Image.Image) -> bool:
        return self._match(image, "ticket_prompt_sweep", threshold=0.86)[1]

    def _boss_ticket_prompt_visible(self, image: Image.Image) -> bool:
        return self._match(image, "boss_ticket_prompt_text", threshold=0.86)[1]

    def _reward_visible(self, image: Image.Image) -> bool:
        return self._match(image, "reward_header", threshold=0.86)[1]

    def _handle_energy_prompt(self) -> None:
        if not self._use_stamina_potions:
            self._click(*ENERGY_PROMPT_CANCEL)
            time.sleep(0.5)
            raise FrontlineTrialStopped("体力不足，未启用使用体力药")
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

    def _ticket_prompt_visible_any(self, image: Image.Image) -> bool:
        return self._ticket_prompt_visible(image) or self._boss_ticket_prompt_visible(
            image
        )

    def _handle_ticket_prompt(self) -> None:
        if not self._use_tickets:
            self._click(*TICKET_PROMPT_CANCEL)
            time.sleep(0.5)
            raise FrontlineTrialStopped(
                "免费扫荡次数已用完，未启用使用次数券"
            )
        self._log("免费扫荡次数已用完，使用次数券继续")
        self._click(*TICKET_PROMPT_CONFIRM)
        time.sleep(0.4)
        self._wait_for(
            "关闭次数券确认框",
            lambda img: not self._ticket_prompt_visible_any(img),
            timeout=5.0,
        )

    # -- sweep content / result -------------------------------------------

    def _click_sweep_content(self, content: str) -> None:
        if content not in FRONTIER_SWEEP_CONTENTS:
            raise FrontlineTrialError(f"未知的扫荡内容: {content}")
        image = self._capture()
        if not self._is_content_modal(image):
            self._save_debug(image, "frontline-content-modal-not-open")
            raise FrontlineTrialError("当前不在选择扫荡内容界面")
        if content == "heavy" and self._match(image, "content_locked")[1]:
            self._save_debug(image, "frontline-heavy-content-locked")
            raise FrontlineTrialError("所选“重型组件寻获”尚未解锁")
        self._click(CONTENT_BUTTON_X[content], CONTENT_BUTTON_Y)

    def _wait_for_sweep_outcome(self, *, timeout: float = 35.0) -> str:
        deadline = time.monotonic() + timeout
        last: Image.Image | None = None
        while time.monotonic() < deadline:
            try:
                image = self._capture()
            except FrontlineTrialError:
                time.sleep(0.25)
                continue
            last = image
            if self._energy_prompt_visible(image):
                return "energy"
            if self._ticket_prompt_visible_any(image):
                return "ticket"
            if self._reward_visible(image):
                return "reward"
            time.sleep(0.25)
        if last is not None:
            path = self._save_debug(last, "frontline-sweep-timeout")
            suffix = f"（截图: {path}）" if path else ""
            raise FrontlineTrialError(f"等待扫荡结果超时{suffix}")
        raise FrontlineTrialError("等待扫荡结果超时")

    def _execute_sweep(self, content: str, index: int, total: int) -> None:
        ticket_confirmed = False
        while True:
            self._click_sweep_content(content)
            while True:
                outcome = self._wait_for_sweep_outcome()
                if outcome == "energy":
                    self._handle_energy_prompt()
                    if not ticket_confirmed:
                        # Refilling closes the energy prompt but does not start
                        # the sweep; click the same content button again.
                        break
                    continue
                if outcome == "ticket":
                    self._handle_ticket_prompt()
                    ticket_confirmed = True
                    continue
                if outcome == "reward":
                    self._log(f"扫荡完成：{index}/{total}")
                    return
            # Only reachable after an energy refill that did not yet start the
            # sweep.  Re-click the content button with the same selection.

    def _cancel_result(self) -> None:
        image = self._capture()
        if not self._reward_visible(image):
            self._save_debug(image, "frontline-result-missing")
            raise FrontlineTrialError("等待扫荡结果时页面已经变化")
        cancel, ok = self._match(image, "reward_cancel", threshold=0.88)
        if not ok:
            self._save_debug(image, "frontline-result-cancel-missing")
            raise FrontlineTrialError("没有找到扫荡结果界面的“取消”按钮")
        self._click(cancel.center_x, cancel.center_y)
        time.sleep(0.5)
        self._wait_for(
            "选择扫荡内容界面",
            self._is_content_modal,
            timeout=8.0,
        )

    # -- returning home ----------------------------------------------------

    def _return_home(self) -> None:
        for _ in range(10):
            image = self._capture()
            if self._is_home(image):
                return
            if self._energy_prompt_visible(image):
                self._click(*ENERGY_PROMPT_CANCEL)
                time.sleep(0.5)
                continue
            if self._ticket_prompt_visible_any(image):
                self._click(*TICKET_PROMPT_CANCEL)
                time.sleep(0.5)
                continue
            if self._reward_visible(image):
                cancel, ok = self._match(image, "reward_cancel", threshold=0.88)
                if ok:
                    self._click(cancel.center_x, cancel.center_y)
                else:
                    self._click(*RESULT_CANCEL)
                time.sleep(0.5)
                continue
            if self._is_content_modal(image):
                self._click(*CONTENT_CLOSE)
                time.sleep(0.5)
                continue
            if self._is_frontline_page(image):
                home_icon, ok = self._match(image, "home_icon")
                if not ok:
                    self._save_debug(image, "frontline-home-icon-missing")
                    raise FrontlineTrialError("无法找到返回主界面的按钮")
                self._log("返回主界面")
                self._click(home_icon.center_x, home_icon.center_y)
                self._wait_for_home(timeout=15.0)
                return
            self._save_debug(image, "frontline-return-home-unknown")
            raise FrontlineTrialError("返回主界面时遇到无法识别的界面")

    # -- main flow ----------------------------------------------------------

    def run(self, config: FrontlineTrialConfig) -> int:
        if config.count < 1:
            raise FrontlineTrialError("执行次数必须大于 0")
        if config.category not in FRONTIER_CATEGORIES:
            raise FrontlineTrialError(f"未知的前线试炼类别: {config.category}")
        valid_stages = FRONTIER_CATEGORIES[config.category]["stages"]
        if config.stage not in valid_stages:
            raise FrontlineTrialError(
                f"关卡“{config.stage}”不属于“{FRONTIER_CATEGORIES[config.category]['label']}”类别"
            )
        if config.sweep_content not in FRONTIER_SWEEP_CONTENTS:
            raise FrontlineTrialError(
                f"未知的扫荡内容: {config.sweep_content}"
            )

        self._find_window()
        assert self._hwnd is not None
        focus_window(self._hwnd, timeout=2.0)
        self._use_tickets = bool(config.use_tickets)
        self._use_stamina_potions = bool(config.use_stamina_potions)
        self._selected_category = config.category

        self._go_to_expand()
        self._enter_frontline_mode()
        self._ensure_category(config.category)
        button = self._find_stage_button(config.stage)
        self._open_stage_sweep(button)

        completed = 0
        try:
            for index in range(1, config.count + 1):
                self._log(
                    f"执行扫荡：{index}/{config.count} · "
                    f"{FRONTIER_SWEEP_CONTENTS[config.sweep_content]['label']}"
                )
                self._execute_sweep(
                    config.sweep_content, index, config.count
                )
                completed = index
                self._cancel_result()

            self._return_home()
            self._log(f"前线试炼扫荡结束，共完成 {completed} 次")
            return completed
        except FrontlineTrialStopped as exc:
            self._log(str(exc), logging.WARNING)
            self._return_home()
            self._log(
                f"前线试炼扫荡提前结束，共完成 {completed}/{config.count} 次",
                logging.WARNING,
            )
            return completed

