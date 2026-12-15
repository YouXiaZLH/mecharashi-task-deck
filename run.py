from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from mecharashi.capture import capture_client
from mecharashi.config import Config, load_config
from mecharashi.console import configure_console_encoding
from mecharashi.resolution import (
    RESOLUTION_KEYS,
    active_profile,
    set_active_profile,
    use_profile,
)
from mecharashi.vision import MatchResult, Template, load_template, match_template
from mecharashi.win32 import (
    WindowInfo,
    click_client,
    find_game_window,
    find_window_by_title,
    focus_window,
    is_elevated,
    set_client_size,
    start_process,
    visible_windows,
    wait_for_game_window,
)

LOGGER = logging.getLogger("mecharashi")

LABELS = {
    "launcher_start": "启动器“开始游戏”",
    "announcement_close": "标题公告关闭按钮",
    "title_enter": "标题界面“进入游戏”",
    "home_factory": "主界面“超级工厂”",
    "home_battle_center": "主界面“作战中心”",
}


def element_label(name: str) -> str:
    return LABELS.get(name, name)


def configure_logging(log_file: Path, verbose: bool) -> None:
    configure_console_encoding()
    LOGGER.setLevel(logging.DEBUG)
    LOGGER.handlers.clear()

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    LOGGER.addHandler(file_handler)

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
    LOGGER.addHandler(console)
    LOGGER.propagate = False


class MecharashiAutomation:
    def __init__(
        self,
        config: Config,
        *,
        run_dir: Path,
        mode: str,
        allow_launch: bool = True,
        dry_run: bool = False,
        debug: bool = False,
        max_seconds: float | None = None,
        resize_enabled: bool = False,
    ) -> None:
        self.config = config
        self.run_dir = run_dir
        self.mode = mode
        self.allow_launch = allow_launch
        self.dry_run = dry_run
        self.debug = debug
        self.resize_enabled = resize_enabled
        self.resolution = active_profile()

        paths = config.section("paths")
        self.game_exe = config.resolve_path(paths["client_exe"])
        self.launcher_exe = (
            config.resolve_path(paths["launcher_exe"]) if paths.get("launcher_exe") else None
        )

        window_cfg = config.section("window")
        self.game_window_cfg = window_cfg.get("game", {})
        self.launcher_window_cfg = window_cfg.get("launcher", {})

        launch_cfg = config.section("launch")
        self.fallback_direct = bool(launch_cfg.get("fallback_direct", True))
        self.wait_for_launcher_seconds = float(launch_cfg.get("wait_for_launcher_seconds", 45))
        self.wait_for_game_seconds = float(launch_cfg.get("wait_for_game_seconds", 100))

        automation_cfg = config.section("automation")
        self.max_seconds = float(
            max_seconds
            if max_seconds is not None
            else automation_cfg.get("max_seconds", 300)
        )
        self.poll_interval = float(automation_cfg.get("poll_interval", 0.8))
        self.click_cooldown = float(automation_cfg.get("click_cooldown_seconds", 1.8))
        self.scale = float(automation_cfg.get("recognition_scale", 0.5))
        self.heartbeat_seconds = float(automation_cfg.get("heartbeat_seconds", 5.0))
        self.action_names = list(automation_cfg.get("actions", []))
        self.home_markers = list(automation_cfg.get("home_markers", []))
        self.launcher_button = str(automation_cfg.get("launcher_button", "launcher_start"))
        self.capture_cfg = automation_cfg.get("capture", {})
        self.game_capture_prefer = str(self.capture_cfg.get("game", "auto"))
        self.launcher_capture_prefer = str(self.capture_cfg.get("launcher", "screen"))

        self.templates: dict[str, Template] = config.load_templates()
        # The launcher is not part of the game's resolution-calibrated UI.
        launcher_template_path = (
            Path(__file__).resolve().parent / "templates" / "launcher_start.png"
        )
        self.base_launcher_template = (
            load_template(launcher_template_path, self.launcher_button)
            if launcher_template_path.is_file()
            else None
        )
        self.thresholds: dict[str, float] = {
            name: float(element.get("threshold", 0.8))
            for name, element in config.section("elements").items()
        }
        self._validate_template_names()

        self.game_window: WindowInfo | None = None
        self.last_click_name: str | None = None
        self.last_click_time = 0.0
        self.frame_count = 0
        self.last_heartbeat = 0.0
        self.unknown_frame_saved = False
        self.last_frame: Image.Image | None = None

    def _validate_template_names(self) -> None:
        needed = set(self.action_names) | set(self.home_markers) | {self.launcher_button}
        missing = sorted(name for name in needed if name not in self.templates)
        if missing:
            raise ValueError(
                "以下配置元素缺少模板: " + ", ".join(missing)
            )

    # -- Window helpers ----------------------------------------------------

    def find_game(self) -> WindowInfo | None:
        return find_game_window(
            self.game_exe,
            title_contains=self.game_window_cfg.get("title_contains"),
            class_name=self.game_window_cfg.get("class_name"),
        )

    def find_launcher(self) -> WindowInfo | None:
        title = self.launcher_window_cfg.get("title_contains", "")
        if title:
            found = find_window_by_title(title)
            if found is not None:
                return found
        # Fall back to any window owned by an executable in the Launcher
        # directory.  This tolerates a launcher title change.
        root = self.config.section("paths").get("root")
        if root:
            launcher_dir = self.config.resolve_path(root) / "Launcher"
            for window in visible_windows():
                if not window.process_path:
                    continue
                try:
                    Path(window.process_path).resolve().relative_to(launcher_dir)
                except (OSError, ValueError):
                    continue
                return window
        return None

    # -- State detection ---------------------------------------------------

    def match(self, image: Image.Image, name: str) -> MatchResult:
        return match_template(image, self.templates[name], scale=self.scale)

    def match_all(self, image: Image.Image) -> dict[str, MatchResult]:
        return {
            name: self.match(image, name) for name in sorted(self.templates)
        }

    def home_matches(self, matches: dict[str, MatchResult]) -> bool:
        if not self.home_markers:
            return False
        return all(
            name in matches and matches[name].score >= self.thresholds[name]
            for name in self.home_markers
        )

    def title_action(self, matches: dict[str, MatchResult]) -> tuple[str, MatchResult] | None:
        for name in self.action_names:
            if name in matches and matches[name].score >= self.thresholds[name]:
                return name, matches[name]
        return None

    def annotate(
        self,
        image: Image.Image,
        matches: dict[str, MatchResult],
        *,
        title: str | None = None,
    ) -> Image.Image:
        canvas = image.copy()
        draw = ImageDraw.Draw(canvas)
        for name, result in matches.items():
            box = active_profile().region_to_native(result.box)
            passed = result.score >= self.thresholds.get(name, 0.8)
            color = (60, 220, 80) if passed else (230, 70, 70)
            draw.rectangle(
                (round(box[0]), round(box[1]), round(box[2]), round(box[3])),
                outline=color,
                width=3,
            )
            draw.text(
                (round(box[0]) + 6, max(4, round(box[1]) - 18)),
                f"{name} {result.score:.3f}",
                fill=color,
            )
        if title:
            draw.rectangle((0, 0, 520, 30), fill=(0, 0, 0))
            draw.text((8, 6), title, fill=(255, 255, 255))
        return canvas

    def save_frame(
        self,
        image: Image.Image,
        matches: dict[str, MatchResult],
        name: str,
        *,
        title: str | None = None,
    ) -> Path:
        path = self.run_dir / name
        self.annotate(image, matches, title=title).save(path)
        LOGGER.debug("已保存画面: %s", path)
        return path

    # -- Launching ---------------------------------------------------------

    def launch_direct(self) -> WindowInfo | None:
        LOGGER.info("直接启动游戏客户端: %s", self.game_exe)
        try:
            start_process(self.game_exe, cwd=self.game_exe.parent)
        except (OSError, FileNotFoundError) as exc:
            LOGGER.error("启动客户端失败: %s", exc)
            return None
        window = wait_for_game_window(
            self.game_exe,
            class_name=self.game_window_cfg.get("class_name"),
            title_contains=self.game_window_cfg.get("title_contains"),
            timeout=self.wait_for_game_seconds,
        )
        if window is None:
            LOGGER.error(
                "等待游戏窗口超时（%ss）。", self.wait_for_game_seconds
            )
        else:
            LOGGER.info("游戏窗口已出现: %s", window.title)
        return window

    def _click_element(self, window: WindowInfo, name: str, result: MatchResult) -> bool:
        LOGGER.info(
            "点击%s  置信度=%.3f  位置=(%.0f, %.0f)",
            element_label(name),
            result.score,
            result.center_x,
            result.center_y,
        )
        profile = active_profile()
        click_x, click_y = profile.to_native(
            result.center_x, result.center_y
        )
        ok = click_client(window.hwnd, click_x, click_y)
        if not ok:
            LOGGER.warning("未能确认点击已生效，后续会按截图重新识别并重试。")
        self.last_click_name = name
        self.last_click_time = time.monotonic()
        return ok

    def launch_with_launcher(self) -> WindowInfo | None:
        if self.launcher_exe is None:
            LOGGER.warning("未配置启动器路径，改为直接启动客户端。")
            return None
        if not is_elevated():
            # The official launcher runs elevated on this installation, and
            # Windows UIPI silently discards synthetic mouse input sent from a
            # medium-integrity process.  A fallback to direct launch is much
            # more reliable than waiting for a click that can never arrive.
            LOGGER.warning(
                "当前脚本不是管理员权限，而官方启动器以管理员权限运行；"
                "Windows 会拦截模拟点击，因此跳过启动器流程，改用直接启动客户端。"
            )
            return None

        launcher = self.find_launcher()
        if launcher is None:
            LOGGER.info("启动官方启动器: %s", self.launcher_exe)
            try:
                start_process(self.launcher_exe, cwd=self.launcher_exe.parent)
            except (OSError, FileNotFoundError) as exc:
                LOGGER.error("启动启动器失败: %s", exc)
                return None

        with use_profile("2560x1351"):
            wait_until = time.monotonic() + self.wait_for_launcher_seconds
            while time.monotonic() < wait_until:
                game = self.find_game()
                if game is not None:
                    return game
                launcher = self.find_launcher()
                if launcher is None:
                    time.sleep(0.5)
                    continue
                focus_window(launcher.hwnd)
                try:
                    image = capture_client(
                        launcher.hwnd, prefer=self.launcher_capture_prefer
                    )
                except (OSError, RuntimeError) as exc:
                    LOGGER.debug("读取启动器画面失败: %s", exc)
                    time.sleep(self.poll_interval)
                    continue
                if self.base_launcher_template is None:
                    LOGGER.warning("缺少启动器按钮模板，跳过启动器识别。")
                    return None
                result = match_template(
                    image, self.base_launcher_template, scale=self.scale
                )
                if result.score >= self.thresholds[self.launcher_button]:
                    LOGGER.info("识别到%s，置信度=%.3f", element_label(self.launcher_button), result.score)
                    self.save_frame(
                        image,
                        {self.launcher_button: result},
                        "launcher-start-screen.png",
                        title="launcher start button matched",
                    )
                    self._click_element(launcher, self.launcher_button, result)
                    LOGGER.info("等待游戏窗口，最长 %.0f 秒...", self.wait_for_game_seconds)
                    game = wait_for_game_window(
                        self.game_exe,
                        class_name=self.game_window_cfg.get("class_name"),
                        title_contains=self.game_window_cfg.get("title_contains"),
                        timeout=self.wait_for_game_seconds,
                    )
                    if game is not None:
                        return game
                    LOGGER.warning("点击启动器后未等到游戏窗口。")
                    return None
                LOGGER.debug(
                    "启动器“开始游戏”识别分数=%.3f（阈值 %.2f）",
                    result.score,
                    self.thresholds[self.launcher_button],
                )
                time.sleep(self.poll_interval)

        LOGGER.warning("在 %.0f 秒内未能在启动器上找到“开始游戏”。", self.wait_for_launcher_seconds)
        return None

    def ensure_game_window(self) -> WindowInfo | None:
        window = self.find_game()
        if window is not None:
            LOGGER.info("检测到已在运行的游戏窗口，直接接管（标题=%s）。", window.title)
            return window

        if not self.allow_launch:
            LOGGER.error("没有找到游戏窗口，且已指定 --no-launch。")
            return None

        if self.mode == "launcher":
            window = self.launch_with_launcher()
            if window is not None:
                return window
            if not self.fallback_direct:
                return None
            LOGGER.warning("启动器流程失败，回退为直接启动客户端。")

        if self.mode in {"direct", "launcher"}:
            return self.launch_direct()

        LOGGER.error("未知启动模式: %s", self.mode)
        return None

    # -- Main automation loop ---------------------------------------------

    def run(self) -> bool:
        started = time.monotonic()
        self.run_dir.mkdir(parents=True, exist_ok=True)

        window = self.ensure_game_window()
        if window is None:
            self._save_client_failure()
            self._write_result(False, "no_game_window", {}, time.monotonic() - started)
            return False
        self.game_window = window

        if window.client_size != self.resolution.size:
            if self.resize_enabled:
                LOGGER.info(
                    "调整游戏客户区: %dx%d -> %dx%d",
                    window.client_size[0],
                    window.client_size[1],
                    self.resolution.width,
                    self.resolution.height,
                )
                try:
                    set_client_size(
                        window.hwnd,
                        self.resolution.width,
                        self.resolution.height,
                    )
                except (OSError, ValueError) as exc:
                    LOGGER.error("调整游戏窗口分辨率失败: %s", exc)
                    self._write_result(
                        False,
                        "resolution_failed",
                        {},
                        time.monotonic() - started,
                    )
                    return False
                window = self.find_game() or window
                self.game_window = window
            else:
                LOGGER.error(
                    "游戏客户区为 %dx%d，当前选择的分辨率为 %s，且未勾选"
                    "“登录后调整游戏窗口分辨率”。请勾选后重试或手动调整窗口。",
                    window.client_size[0],
                    window.client_size[1],
                    self.resolution.key,
                )
                self._write_result(
                    False,
                    "resolution_mismatch",
                    {},
                    time.monotonic() - started,
                )
                return False

        # Bring the game forward once so real-screen fallback capture and later
        # clicks have a stable foreground target.  PrintWindow still works if
        # something momentarily covers the window.
        focus_window(window.hwnd)

        LOGGER.info("开始按截图状态识别界面（单轮超时 %.0f 秒）。", self.max_seconds)
        deadline = time.monotonic() + self.max_seconds
        last_progress_state = None

        while time.monotonic() < deadline:
            window = self.find_game()
            if window is None:
                LOGGER.warning("游戏窗口已消失，等待重新出现...")
                window = wait_for_game_window(
                    self.game_exe,
                    class_name=self.game_window_cfg.get("class_name"),
                    title_contains=self.game_window_cfg.get("title_contains"),
                    timeout=min(15.0, max(0.0, deadline - time.monotonic())),
                )
                if window is None:
                    break
                focus_window(window.hwnd)

            try:
                image = capture_client(window.hwnd, prefer=self.game_capture_prefer)
            except (OSError, RuntimeError) as exc:
                LOGGER.warning("截图失败: %s", exc)
                time.sleep(self.poll_interval)
                continue

            self.frame_count += 1
            self.last_frame = image
            if self.debug:
                image.save(self.run_dir / f"frame-{self.frame_count:04d}.png")

            # The home screen is checked first: it is the stop condition.  We
            # require all configured home markers so a transient splash cannot
            # be mistaken for a successful login.
            home_results = {
                name: self.match(image, name) for name in self.home_markers
            }
            if self.home_markers and self.home_matches(home_results):
                scores = ", ".join(
                    f"{name}={result.score:.3f}" for name, result in home_results.items()
                )
                LOGGER.info("已到达主界面，自动登录完成（%s）。", scores)
                final_matches = {**home_results}
                self.save_frame(
                    image, final_matches, "final-home.png", title="main menu detected"
                )
                self._write_result(
                    True,
                    "main_menu",
                    {name: asdict(result) for name, result in final_matches.items()},
                    time.monotonic() - started,
                )
                return True

            if self.dry_run:
                all_results = self.match_all(image)
                LOGGER.info("试运行：当前没有停在主界面。各模板分数：")
                for name, result in sorted(all_results.items()):
                    LOGGER.info(
                        "  %-22s %.3f (阈值 %.2f, 中心 %.0f, %.0f)",
                        name,
                        result.score,
                        self.thresholds.get(name, 0.8),
                        result.center_x,
                        result.center_y,
                    )
                best_action = self.title_action(all_results)
                if best_action:
                    LOGGER.info(
                        "试运行：下一步将点击 %s", element_label(best_action[0])
                    )
                else:
                    LOGGER.info("试运行：未命中任何可点击元素，可能正在加载或需要人工查看。")
                self.save_frame(
                    image,
                    all_results,
                    "dry-run.png",
                    title="dry run detection",
                )
                self._write_result(
                    False,
                    "dry_run",
                    {name: asdict(result) for name, result in all_results.items()},
                    time.monotonic() - started,
                )
                return False

            action = None
            # Re-check all configured title elements; order is user-controlled
            # so the announcement close button always wins over the enter
            # button that sits underneath it.
            for name in self.action_names:
                result = self.match(image, name)
                if result.score >= self.thresholds[name]:
                    action = (name, result)
                    break

            if action is not None:
                name, result = action
                state_name = name
                if state_name != last_progress_state:
                    LOGGER.info(
                        "识别到%s（置信度=%.3f）。",
                        element_label(name),
                        result.score,
                    )
                    last_progress_state = state_name
                since_click = time.monotonic() - self.last_click_time
                if (
                    self.last_click_name == name
                    and since_click < self.click_cooldown
                ):
                    time.sleep(self.poll_interval)
                    continue
                self._click_element(window, name, result)
                if name == "title_enter":
                    LOGGER.info("已点击“进入游戏”，等待自动登录加载到主界面...")
                if self.debug:
                    self.save_frame(
                        image,
                        {name: result},
                        f"action-{name}-{self.frame_count:04d}.png",
                        title=f"click {name}",
                    )
                time.sleep(max(0.2, self.poll_interval / 2))
                continue

            # Unknown / loading screen.  Do not guess on arbitrary coordinates:
            # a wrong click here can open game content or a purchase dialog.
            now = time.monotonic()
            if now - self.last_heartbeat >= self.heartbeat_seconds:
                self.last_heartbeat = now
                LOGGER.info(
                    "暂未识别到已知界面，继续等待（已运行 %.0f 秒）。",
                    now - started,
                )
                if not self.unknown_frame_saved:
                    self.unknown_frame_saved = True
                    self.save_frame(
                        image,
                        {},
                        "unknown-state.png",
                        title="unknown screen - waiting",
                    )

            time.sleep(self.poll_interval)

        LOGGER.error("在 %.0f 秒内未能完成自动登录。", self.max_seconds)
        self._save_client_failure()
        self._write_result(
            False,
            "timeout",
            {},
            time.monotonic() - started,
        )
        return False

    # -- Diagnostics -------------------------------------------------------

    def _save_client_failure(self) -> None:
        try:
            path = self.run_dir / "client-failure.png"
            image = self.last_frame
            if image is None and self.game_window is not None:
                image = capture_client(
                    self.game_window.hwnd, prefer=self.game_capture_prefer
                )
            if image is None:
                LOGGER.warning("没有可保存的游戏客户区截图。")
                return
            image.save(path)
            LOGGER.error("已保存最终游戏客户区截图: %s", path)
        except (OSError, RuntimeError) as exc:
            LOGGER.warning("保存游戏客户区截图失败: %s", exc)

    def _write_result(
        self,
        success: bool,
        state: str,
        matches: dict[str, Any],
        elapsed: float,
    ) -> None:
        payload = {
            "success": success,
            "state": state,
            "elapsed_seconds": round(elapsed, 2),
            "frames": self.frame_count,
            "mode": self.mode,
            "dry_run": self.dry_run,
            "resolution": self.resolution.as_dict(),
            "client_size": list(self.resolution.size),
            "matches": matches,
            "game_window": (
                {
                    "title": self.game_window.title if self.game_window else None,
                    "hwnd": self.game_window.hwnd if self.game_window else None,
                }
            ),
        }
        path = self.run_dir / "result.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        LOGGER.debug("结果已写入 %s", path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    default_config = Path(__file__).resolve().parent / "config.json"
    parser = argparse.ArgumentParser(
        description="钢岚（Mecharashi）启动 + 自动登录截图识别脚本"
    )
    parser.add_argument(
        "--config",
        default=str(default_config),
        help="配置文件路径（默认：项目目录下的 config.json）",
    )
    parser.add_argument(
        "--mode",
        choices=["launcher", "direct"],
        default=None,
        help="启动方式：launcher=先点官方启动器，direct=直接启动客户端；默认读配置",
    )
    parser.add_argument(
        "--no-launch",
        action="store_true",
        help="只接管当前游戏窗口，不启动任何程序",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只截图识别一次并报告，不点击任何按钮",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="保存每帧截图和更多日志，便于校准新模板",
    )
    parser.add_argument(
        "--max-seconds",
        type=float,
        default=None,
        help="自动登录阶段最长等待时间（秒），默认读配置",
    )
    parser.add_argument(
        "--resolution",
        choices=list(RESOLUTION_KEYS),
        default="2560x1351",
        help="游戏客户区分辨率档位；默认 2560x1351",
    )
    parser.add_argument(
        "--resize",
        action="store_true",
        help="登录前把游戏客户区调整到 --resolution 指定的尺寸",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="在控制台输出 DEBUG 日志",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_console_encoding()
    args = parse_args(argv)
    set_active_profile(args.resolution)
    current_profile = active_profile()
    config = load_config(args.config)
    automation_cfg = config.data.setdefault("automation", {})
    if isinstance(automation_cfg, dict):
        automation_cfg["template_dir"] = str(current_profile.template_root())

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    run_dir = Path(__file__).resolve().parent / "artifacts" / "runs" / timestamp
    run_dir.mkdir(parents=True, exist_ok=True)
    configure_logging(run_dir / "run.log", args.verbose)

    mode = args.mode or str(config.section("launch").get("mode", "direct")).lower()
    if mode not in {"launcher", "direct"}:
        LOGGER.error("配置中的 launch.mode 只能是 launcher 或 direct，当前=%s", mode)
        return 2

    LOGGER.info("运行目录: %s", run_dir)
    LOGGER.info("启动方式: %s%s", mode, "（试运行，不点击）" if args.dry_run else "")
    LOGGER.info(
        "目标客户区: %s%s",
        current_profile.key,
        "（登录前调整）" if args.resize else "（不调整窗口）",
    )

    try:
        automation = MecharashiAutomation(
            config,
            run_dir=run_dir,
            mode=mode,
            allow_launch=not args.no_launch,
            dry_run=args.dry_run,
            debug=args.debug,
            max_seconds=args.max_seconds,
            resize_enabled=args.resize,
        )
    except (OSError, ValueError, KeyError) as exc:
        LOGGER.error("初始化失败: %s", exc)
        return 2

    try:
        success = automation.run()
    except KeyboardInterrupt:
        LOGGER.warning("用户中断。")
        return 130
    except Exception:
        LOGGER.exception("脚本异常退出。")
        return 1

    if success:
        LOGGER.info("流程完成：游戏已启动并自动登录到主界面。")
        return 0
    if args.dry_run:
        LOGGER.info("试运行结束，未执行点击。")
        return 0
    LOGGER.error("流程未完成，请查看运行目录中的截图和日志。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
