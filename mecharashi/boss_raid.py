"""Screenshot-driven automation for the Boss Elimination (首领剿灭) sweep flow.

Only the sweep path is automated.  The mode's "战斗" (battle) button is never
clicked; a stage is selected and then swept using the game's sweep and
"再次扫荡" buttons.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

from .capture import capture_client
from .resolution import active_profile
from .task_model import (
    BOSS_BATTLE_RECORDS,
    BOSS_CROSSROAD_STAGE,
    BOSS_DROP_RANGES,
    BOSS_STAGE_NAMES,
    DEFAULT_BOSS_DROP_RANGE,
    DEFAULT_BOSS_RECORD,
)
from .vision import MatchResult, Template, load_template, match_template
from .win32 import (
    click_client,
    find_game_window,
    focus_window,
    move_cursor_client,
    user32,
)

LOGGER = logging.getLogger("mecharashi.boss")


class BossRaidError(RuntimeError):
    """Raised when the game does not look like a known sweep state."""


class BossRaidStopped(Exception):
    """Expected early stop because a resource option is not enabled."""


@dataclass(frozen=True)
class BossRaidConfig:
    stage: str
    count: int = 1
    use_tickets: bool = False
    use_stamina_potions: bool = False
    battle_record: str = DEFAULT_BOSS_RECORD
    drop_range: str = DEFAULT_BOSS_DROP_RANGE


# Coordinates below use the calibrated 2560x1351 client area.  The game's
# window/title and templates are still matched at runtime so we only click on
# a page whose state has been confirmed.
HOME_BATTLE_CENTER = (2295, 1190)
CARD_CLICK_OFFSET_Y = -300
SWEEP_OUTSIDE = (1250, 1310)
RECORD_BUTTON_CENTERS = {
    "01": (1829, 375),
    "02": (1829, 738),
    "03": (1829, 1100),
}
REWARD_CANCEL = (955, 950)
# Use the right-hand part of the 再次扫荡 button.  The ticket/energy prompt
# buttons overlap the left/centre portion of the same screen area; clicking
# here still hits 再次扫荡 but cannot accidentally activate those prompts if
# they render during the mouse-down/up interval.
REWARD_AGAIN = (1720, 980)
DROP_RANGE_BUTTON = (1180, 1206)
DROP_RANGE_OPTION_Y = (880, 962, 1044, 1125)
DROP_RANGE_OPTION_X = 1200
STAGE_WHEEL_POSITION = (600, 500)
STAGE_ONE_CLICK = (600, 250)
STAGE_SELECT_REGION = (90, 150, 850, 1150)
STAGE_SWEEP_REGION = (1600, 1120, 2085, 1300)
REWARD_COUNT_REGION = (1475, 1035, 1735, 1085)
TICKET_COUNT_REGION = (2060, 15, 2170, 95)
# Upper part of the prompt buttons avoids the energy-refill buttons that can
# appear immediately afterwards at the lower centre of the screen.
TICKET_PROMPT_CONFIRM = (1400, 900)
TICKET_PROMPT_CANCEL = (1052, 925)
ENERGY_PROMPT_ITEM = (1050, 550)
ENERGY_PROMPT_USE = (1494, 976)
ENERGY_PROMPT_CANCEL = (1065, 975)


def _crop_signature(image: Image.Image, box: tuple[int, int, int, int]) -> np.ndarray:
    left, top, right, bottom = active_profile().region_to_native(box)
    return np.asarray(
        image.crop(
            (
                int(round(left)),
                int(round(top)),
                int(round(right)),
                int(round(bottom)),
            )
        ).convert("L"),
        dtype=np.float32,
    )


def _mean_difference(left: np.ndarray, right: np.ndarray) -> float:
    if left.shape != right.shape:
        return 255.0
    return float(np.mean(np.abs(left - right)))


class BossRaidAutomation:
    def __init__(
        self,
        *,
        game_exe: str | Path,
        window_cfg: dict[str, Any],
        templates_dir: str | Path,
        boss_templates_dir: str | Path,
        debug_dir: str | Path | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.game_exe = Path(game_exe)
        self.title_contains = window_cfg.get("title_contains")
        self.class_name = window_cfg.get("class_name")
        self.templates_dir = Path(templates_dir)
        self.boss_templates_dir = Path(boss_templates_dir)
        self.debug_dir = Path(debug_dir) if debug_dir else None
        self._log_callback = log
        self._hwnd: int | None = None
        self._use_tickets = False
        self._use_stamina_potions = False
        self._battle_record = DEFAULT_BOSS_RECORD
        self._templates: dict[str, Template] = {}
        self._stage_templates: dict[str, Template] = {}
        self._load_templates()

    # -- logging / templates ----------------------------------------------

    def _log(self, message: str, level: int = logging.INFO) -> None:
        LOGGER.log(level, message)
        if self._log_callback is not None:
            self._log_callback(message)

    def _load(self, directory: Path, filename: str, name: str) -> Template:
        template = load_template(directory / filename, name)
        if max(template.image.size) > 1000:
            raise BossRaidError(f"模板尺寸异常: {filename}")
        return template

    def _load_templates(self) -> None:
        base = self.templates_dir
        boss = self.boss_templates_dir
        self._templates = {
            "home_settings": self._load(
                base, "home_settings.png", "home_settings"
            ),
            "home_battle_center": self._load(
                base, "home_battle_center.png", "home_battle_center"
            ),
            "nav_battle_expand": self._load(
                boss, "nav_battle_expand.png", "nav_battle_expand"
            ),
            "nav_expand_boss_card": self._load(
                boss, "nav_expand_boss_card.png", "nav_expand_boss_card"
            ),
            "boss_header": self._load(boss, "boss_header.png", "boss_header"),
            "boss_home_icon": self._load(boss, "boss_home_icon.png", "boss_home_icon"),
            "stage_sweep_text": self._load(
                boss, "stage_sweep_text.png", "stage_sweep_text"
            ),
            "stage_ticket_cost": self._load(
                boss, "stage_ticket_cost.png", "stage_ticket_cost"
            ),
            "record_header": self._load(boss, "record_header.png", "record_header"),
            "reward_header": self._load(boss, "reward_header.png", "reward_header"),
            "drop_menu_header": self._load(
                boss, "drop_menu_header.png", "drop_menu_header"
            ),
            "ticket_prompt_text": self._load(
                boss, "ticket_prompt_text.png", "ticket_prompt_text"
            ),
            "reward_ticket_cost": self._load(
                boss, "reward_ticket_cost.png", "reward_ticket_cost"
            ),
            "energy_prompt_title": self._load(
                boss, "energy_prompt_title.png", "energy_prompt_title"
            ),
        }
        # Only dark/unselected row templates are needed; selecting stage 1
        # first guarantees every other stage row is unselected.
        self._stage_templates = {
            stage: self._load(boss, f"stage_{index:02d}.png", f"stage_{stage}")
            for index, stage in enumerate(BOSS_STAGE_NAMES, start=1)
        }

    # -- window and image helpers -----------------------------------------

    def _find_window(self):
        window = find_game_window(
            self.game_exe,
            title_contains=self.title_contains,
            class_name=self.class_name,
        )
        if window is None:
            raise BossRaidError("没有找到游戏窗口")
        self._hwnd = window.hwnd
        return window

    def _capture(self) -> Image.Image:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        try:
            return capture_client(self._hwnd, prefer="auto")
        except (OSError, RuntimeError) as exc:
            raise BossRaidError(f"截取游戏画面失败: {exc}") from exc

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

    def _click(self, x: float, y: float, *, hold: float = 0.08) -> None:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        native_x, native_y = active_profile().to_native(x, y)
        ok = click_client(self._hwnd, native_x, native_y, hold=hold)
        if not ok:
            raise BossRaidError(f"点击 ({x:.0f}, {y:.0f}) 失败：游戏窗口不在前台")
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
            except BossRaidError:
                time.sleep(interval)
                continue
            last = image
            if predicate(image):
                return image
            time.sleep(interval)
        if last is not None:
            path = self._save_debug(last, "boss-wait-timeout")
            suffix = f"（截图: {path}）" if path else ""
            raise BossRaidError(f"等待“{description}”超时{suffix}")
        raise BossRaidError(f"等待“{description}”超时")

    # -- page detection ----------------------------------------------------

    def _is_home(self, image: Image.Image) -> bool:
        return self._match(image, "home_settings", threshold=0.86)[1]

    def _wait_for_home(self, timeout: float = 20.0) -> Image.Image:
        return self._wait_for("主界面", self._is_home, timeout=timeout)

    def _wait_for_template(
        self, name: str, description: str, *, timeout: float = 15.0
    ) -> tuple[Image.Image, MatchResult]:
        holder: dict[str, MatchResult] = {}

        def predicate(image: Image.Image) -> bool:
            result, ok = self._match(image, name)
            if ok:
                holder["match"] = result
            return ok

        image = self._wait_for(description, predicate, timeout=timeout)
        return image, holder["match"]

    # -- navigation --------------------------------------------------------

    def _go_to_boss_page(self) -> None:
        self._log("检查游戏是否在主界面...")
        home_image = self._wait_for_home(timeout=5.0)
        self._save_debug(home_image, "boss-step-home")
        if not self._is_home(home_image):
            raise BossRaidError("游戏不在主界面")

        self._log("点击作战中心")
        self._click(*HOME_BATTLE_CENTER)
        try:
            _, tab = self._wait_for_template(
                "nav_battle_expand", "作战中心页面", timeout=10.0
            )
        except BossRaidError:
            # One retry covers a missed click during a transition.
            self._log("作战中心尚未打开，重试一次")
            self._click(*HOME_BATTLE_CENTER)
            _, tab = self._wait_for_template(
                "nav_battle_expand", "作战中心页面", timeout=12.0
            )

        self._click(tab.center_x, tab.center_y)
        try:
            image, card = self._wait_for_template(
                "nav_expand_boss_card", "拓展委托页面", timeout=10.0
            )
        except BossRaidError:
            self._log("拓展委托尚未打开，重试一次")
            # The tab is still visible if the first click was missed.
            self._click(tab.center_x, tab.center_y)
            image, card = self._wait_for_template(
                "nav_expand_boss_card", "拓展委托页面", timeout=12.0
            )
        self._save_debug(image, "boss-step-expand")

        # Click the card image above the title.  Some window layouts treat a
        # click on the title strip as a selection instead of opening the mode.
        card_x = card.center_x
        card_y = card.center_y + CARD_CLICK_OFFSET_Y
        self._click(card_x, card_y)
        try:
            image, _ = self._wait_for_template(
                "boss_header", "首领剿灭页面", timeout=3.0
            )
        except BossRaidError:
            # Some window layouts need a second click: the first only selects
            # the card in the carousel.
            self._log("首领剿灭卡片尚未打开，再次点击")
            self._click(card_x, card_y)
            image, _ = self._wait_for_template(
                "boss_header", "首领剿灭页面", timeout=15.0
            )
        self._save_debug(image, "boss-step-page")

    def _return_home(self) -> None:
        image = self._capture()
        if self._is_home(image):
            return
        reward, reward_ok = self._match(image, "reward_header", threshold=0.86)
        record, record_ok = self._match(image, "record_header", threshold=0.86)
        if reward_ok:
            self._log("关闭奖励界面")
            self._click(*REWARD_CANCEL)
            time.sleep(0.4)
            image = self._capture()
            record, record_ok = self._match(image, "record_header", threshold=0.86)
        if record_ok:
            self._log("关闭作战记录界面")
            self._click(*SWEEP_OUTSIDE)
            time.sleep(0.4)
            image = self._capture()
        home_icon, ok = self._match(image, "boss_home_icon", threshold=0.86)
        if not ok:
            raise BossRaidError("无法在首领剿灭页面找到主页按钮")
        self._click(home_icon.center_x, home_icon.center_y)
        self._wait_for_home(timeout=15.0)
        self._log("已返回主界面")

    # -- stage selection ---------------------------------------------------

    def _focus_for_wheel(self) -> None:
        if self._hwnd is None:
            self._find_window()
        assert self._hwnd is not None
        focus_window(self._hwnd, timeout=1.0)
        native_x, native_y = active_profile().to_native(*STAGE_WHEEL_POSITION)
        move_cursor_client(self._hwnd, native_x, native_y)
        time.sleep(0.1)

    def _wheel(self, notches: int) -> None:
        delta = 120 * int(notches)
        user32.mouse_event(0x0800, 0, 0, delta, None)

    def _scroll_stage_list_to_top(self) -> None:
        self._focus_for_wheel()
        for _ in range(60):
            self._wheel(1)
            time.sleep(0.02)
        time.sleep(0.7)

    def _row_brightness(self, image: Image.Image, y: float) -> float:
        native = active_profile().region_to_native((790, y - 8, 815, y + 8))
        left = max(0, int(round(native[0])))
        right = min(image.width, int(round(native[2])))
        top = max(0, int(round(native[1])))
        bottom = min(image.height, int(round(native[3])))
        if right <= left or bottom <= top:
            return 0.0
        crop = np.asarray(image.crop((left, top, right, bottom)).convert("L"))
        return float(crop.mean())

    def _choose_stage_one(self) -> None:
        self._scroll_stage_list_to_top()
        for attempt in range(3):
            self._click(*STAGE_ONE_CLICK)
            time.sleep(0.5)
            image = self._capture()
            if self._row_brightness(image, 235) > 150:
                self._save_debug(image, "boss-step-stage1")
                return
            self._log(f"灰烬重燃尚未选中（第 {attempt + 1} 次），继续重试")
            self._scroll_stage_list_to_top()
        raise BossRaidError("无法选中首领剿灭的关卡列表首项")

    def _find_and_click_stage(self, stage: str) -> None:
        template = self._stage_templates[stage]
        for step in range(36):
            image = self._capture()
            result = match_template(
                image,
                template,
                scale=0.5,
                region=STAGE_SELECT_REGION,
            )
            if result.score >= 0.86:
                self._click(result.center_x, result.center_y)
                time.sleep(0.5)
                after = self._capture()
                if self._row_brightness(after, result.center_y) > 150:
                    self._save_debug(after, "boss-step-stage-selected")
                    return
                # One retry on the already located row.
                self._click(result.center_x, result.center_y)
                time.sleep(0.5)
                after = self._capture()
                if self._row_brightness(after, result.center_y) > 150:
                    self._save_debug(after, "boss-step-stage-selected")
                    return
                raise BossRaidError(f"点击“{stage}”后没有确认到选中状态")
            if step % 2 == 0:
                self._focus_for_wheel()
            self._wheel(-2)
            time.sleep(0.25)
        image = self._capture()
        self._save_debug(image, "boss-stage-not-found")
        raise BossRaidError(f"在关卡列表中没有找到“{stage}”")

    def _select_stage(self, stage: str) -> None:
        if stage not in BOSS_STAGE_NAMES:
            raise BossRaidError(f"未知的首领剿灭关卡: {stage}")
        self._log(f"选择关卡：{stage}")
        self._choose_stage_one()
        if stage == "灰烬重燃":
            return
        self._find_and_click_stage(stage)
        self._log(f"已选中关卡：{stage}")

    def _set_drop_range(self, drop_range: str) -> None:
        if drop_range not in BOSS_DROP_RANGES:
            raise BossRaidError(f"未知的掉落范围: {drop_range}")
        index = list(BOSS_DROP_RANGES).index(drop_range)
        self._log(f"设置十字路往事掉落范围: {BOSS_DROP_RANGES[drop_range]['game_label']}")
        self._click(*DROP_RANGE_BUTTON)
        try:
            self._wait_for(
                "掉落范围菜单",
                lambda image: self._match(
                    image, "drop_menu_header", threshold=0.84
                )[1],
                timeout=5.0,
            )
        except BossRaidError:
            # Maybe the click missed; retry once.
            self._click(*DROP_RANGE_BUTTON)
            self._wait_for(
                "掉落范围菜单",
                lambda image: self._match(
                    image, "drop_menu_header", threshold=0.84
                )[1],
                timeout=5.0,
            )
        self._click(DROP_RANGE_OPTION_X, DROP_RANGE_OPTION_Y[index])
        time.sleep(0.6)
        # Verify the menu closed; if it did not, try the option once more.
        image = self._capture()
        if self._match(image, "drop_menu_header", threshold=0.84)[1]:
            self._click(DROP_RANGE_OPTION_X, DROP_RANGE_OPTION_Y[index])
            time.sleep(0.6)
            image = self._capture()
            if self._match(image, "drop_menu_header", threshold=0.84)[1]:
                self._save_debug(image, "boss-drop-range-failed")
                raise BossRaidError("掉落范围菜单没有关闭")

    # -- sweep flow --------------------------------------------------------

    def _sweep_count_signature(self, image: Image.Image) -> np.ndarray:
        return _crop_signature(image, REWARD_COUNT_REGION)

    def _find_stage_sweep_button(self, image: Image.Image) -> MatchResult:
        result, ok = self._match(image, "stage_sweep_text")
        if not ok:
            raise BossRaidError("首领剿灭页面没有找到“扫荡”按钮")
        return result

    def _start_first_sweep(self) -> None:
        # Confirm the stage page before touching any bottom-right control.  The
        # battle button is deliberately never used by this automation.
        image = self._capture()
        if self._match(image, "reward_header", threshold=0.86)[1] or self._match(
            image, "record_header", threshold=0.86
        )[1]:
            raise BossRaidError("准备开始扫荡时出现了意外的弹窗")
        if not self._match(image, "boss_header", threshold=0.86)[1]:
            raise BossRaidError("当前不在首领剿灭页面，已取消点击")
        if not self._use_tickets and self._match(
            image,
            "stage_ticket_cost",
            region=STAGE_SWEEP_REGION,
            threshold=0.90,
        )[1]:
            raise BossRaidStopped("免费扫荡次数已用完，未启用使用次数券")
        sweep = self._find_stage_sweep_button(image)
        self._log("点击“扫荡”（不进入战斗）")
        self._click(sweep.center_x, sweep.center_y)

        self._wait_for(
            "选择作战记录",
            lambda img: self._match(img, "record_header", threshold=0.86)[1],
            timeout=8.0,
        )

    def _ticket_prompt_visible(self, image: Image.Image) -> bool:
        # The prompt text is "将消耗 [次数券] 1，是否进行扫荡？".
        # 16:9 templates can fall below 0.88 when the dimmed background
        # changes; the text itself is still distinctive.
        return self._match(image, "ticket_prompt_text", threshold=0.80)[1]

    def _reward_has_ticket_cost(self, image: Image.Image) -> bool:
        return bool(
            self._match(
                image,
                "reward_ticket_cost",
                region=REWARD_COUNT_REGION,
                threshold=0.86,
            )[1]
        )

    def _ticket_count_signature(self, image: Image.Image) -> np.ndarray:
        return _crop_signature(image, TICKET_COUNT_REGION)

    def _confirm_ticket_prompt(self) -> None:
        if not self._use_tickets:
            self._click(*TICKET_PROMPT_CANCEL)
            time.sleep(0.4)
            raise BossRaidStopped("免费扫荡次数已用完，未启用使用次数券")
        self._log("免费扫荡次数已用完，使用次数券继续扫荡")
        # The confirmation button can ignore a click while the dialog is
        # still animating in.  Click with a visible hold and retry until the
        # prompt actually disappears.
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
        raise BossRaidError("次数券确认后提示框仍未关闭")

    def _energy_prompt_visible(self, image: Image.Image) -> bool:
        return self._match(image, "energy_prompt_title", threshold=0.86)[1]

    def _retry_record_after_energy(self) -> None:
        image = self._capture()
        if self._match(image, "reward_header", threshold=0.86)[1]:
            return
        if self._energy_prompt_visible(image) or self._ticket_prompt_visible(image):
            return
        if self._match(image, "record_header", threshold=0.86)[1]:
            self._log(f"使用体力药后重新选择作战记录 {self._battle_record}")
            self._click(*RECORD_BUTTON_CENTERS[self._battle_record])
            time.sleep(0.4)

    def _handle_energy_prompt(self) -> None:
        if not self._use_stamina_potions:
            self._click(*ENERGY_PROMPT_CANCEL)
            time.sleep(0.5)
            raise BossRaidStopped("体力不足，未启用使用体力药")

        self._log("体力不足，使用体力药（备用能源）")
        # Select the 道具兑换 tab explicitly so this flow can never fall back
        # to the 纯晶兑换 tab.  The left card uses 备用能源.
        self._click(*ENERGY_PROMPT_ITEM)
        time.sleep(0.3)
        self._click(*ENERGY_PROMPT_USE)
        time.sleep(1.0)
        # Using one item does not close the refill screen automatically.
        # Wait for its normal title to return (the short success toast
        # replaces it), then close the screen.  The attempted sweep is
        # retried from the record overlay with the replenished energy.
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
        self._retry_record_after_energy()

    def _wait_for_reward_after_action(
        self,
        previous: Image.Image | None,
        *,
        ticket_cost_expected: bool = False,
        timeout: float = 25.0,
    ) -> Image.Image:
        before_signature = (
            self._sweep_count_signature(previous) if previous is not None else None
        )
        before_tickets = (
            self._ticket_count_signature(previous) if previous is not None else None
        )
        deadline = time.monotonic() + timeout
        reward_disappeared = False
        ticket_prompt_seen = False
        while time.monotonic() < deadline:
            image = self._capture()
            # Resource prompts can sit on top of the record or reward overlay.
            # Check them before the reward header so a dimmed overlay behind a
            # modal is not mistaken for a completed sweep.
            if self._energy_prompt_visible(image):
                self._handle_energy_prompt()
                previous = None
                before_signature = None
                before_tickets = None
                ticket_cost_expected = False
                ticket_prompt_seen = False
                reward_disappeared = False
                continue
            if self._ticket_prompt_visible(image) and not ticket_prompt_seen:
                self._confirm_ticket_prompt()
                ticket_prompt_seen = True
                self._wait_for(
                    "关闭次数券确认框",
                    lambda img: not self._ticket_prompt_visible(img),
                    timeout=5.0,
                )
                continue
            reward_ok = self._match(image, "reward_header", threshold=0.86)[1]
            if not reward_ok:
                reward_disappeared = True
                time.sleep(0.2)
                continue
            if previous is None:
                time.sleep(0.4)
                after = self._capture()
                if self._match(after, "reward_header", threshold=0.86)[1]:
                    return after
                continue
            use_ticket_signal = ticket_cost_expected or ticket_prompt_seen
            if use_ticket_signal:
                signal = (
                    before_tickets is not None
                    and _mean_difference(
                        before_tickets, self._ticket_count_signature(image)
                    )
                    > 1.0
                )
            else:
                signal = (
                    before_signature is not None
                    and _mean_difference(
                        before_signature, self._sweep_count_signature(image)
                    )
                    > 1.5
                )
            if signal or (reward_disappeared and not use_ticket_signal):
                time.sleep(0.8)
                after = self._capture()
                if self._match(after, "reward_header", threshold=0.86)[1]:
                    return after
            time.sleep(0.25)
        image = self._capture()
        self._save_debug(image, "boss-wait-next-reward")
        raise BossRaidError("点击“再次扫荡”后未识别到新的奖励界面")

    def _click_record(self, record: str) -> None:
        if record not in BOSS_BATTLE_RECORDS:
            raise BossRaidError(f"未知的作战记录: {record}")
        self._log(f"使用作战记录 {record} 进行扫荡")
        self._click(*RECORD_BUTTON_CENTERS[record])
        self._wait_for_reward_after_action(None)

    def _click_again(self) -> None:
        self._click(*REWARD_AGAIN)

    def _finish_and_home(self) -> None:
        image = self._capture()
        if self._match(image, "reward_header", threshold=0.86)[1]:
            self._click(*REWARD_CANCEL)
            time.sleep(0.5)
            image = self._capture()
        if self._match(image, "record_header", threshold=0.86)[1]:
            self._click(*SWEEP_OUTSIDE)
            time.sleep(0.5)
            image = self._capture()
        if self._is_home(image):
            return
        home_icon, ok = self._match(image, "boss_home_icon", threshold=0.86)
        if not ok:
            # The stage page should be visible now.
            header_ok = self._match(image, "boss_header", threshold=0.86)[1]
            if not header_ok:
                self._save_debug(image, "boss-finish-unknown")
                raise BossRaidError("扫荡结束，但无法识别主页按钮")
            raise BossRaidError("扫荡结束，但没有找到主页按钮")
        self._log("返回主界面")
        self._click(home_icon.center_x, home_icon.center_y)
        self._wait_for_home(timeout=15.0)

    def run(self, config: BossRaidConfig) -> int:
        """Execute sweep-only boss runs. Returns the completed sweep count."""
        if config.count < 1:
            raise BossRaidError("执行次数必须大于 0")
        if config.stage not in BOSS_STAGE_NAMES:
            raise BossRaidError(f"未知的首领剿灭关卡: {config.stage}")
        if config.battle_record not in BOSS_BATTLE_RECORDS:
            raise BossRaidError(f"未知的作战记录: {config.battle_record}")
        if config.drop_range not in BOSS_DROP_RANGES:
            raise BossRaidError(f"未知的掉落范围: {config.drop_range}")

        self._find_window()
        focus_window(self._hwnd, timeout=2.0)
        self._use_tickets = bool(config.use_tickets)
        self._use_stamina_potions = bool(config.use_stamina_potions)
        self._battle_record = config.battle_record
        self._go_to_boss_page()
        self._select_stage(config.stage)
        if config.stage == BOSS_CROSSROAD_STAGE:
            self._set_drop_range(config.drop_range)

        completed = 0
        try:
            self._start_first_sweep()
            self._click_record(config.battle_record)
            image = self._capture()
            completed = 1
            self._log(f"扫荡完成：1/{config.count}")

            while completed < config.count:
                ticket_cost = self._reward_has_ticket_cost(image)
                if ticket_cost and not self._use_tickets:
                    raise BossRaidStopped(
                        "免费扫荡次数已用完，未启用使用次数券"
                    )
                self._click_again()
                image = self._wait_for_reward_after_action(
                    image, ticket_cost_expected=ticket_cost
                )
                completed += 1
                self._log(f"扫荡完成：{completed}/{config.count}")
        except BossRaidStopped as exc:
            self._log(str(exc), logging.WARNING)
            self._finish_and_home()
            self._log(
                f"首领剿灭扫荡提前结束，共完成 {completed}/{config.count} 次",
                logging.WARNING,
            )
            return completed

        self._finish_and_home()
        self._log(f"首领剿灭扫荡结束，共完成 {completed} 次")
        return completed
