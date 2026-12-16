"""Execute a persisted task queue (used by the visual dashboard).

The runner executes implemented tasks in queue order:

* ``start_game`` -> the existing screenshot login automation in ``run.py``
* ``boss_raid``  -> the sweep-only Boss Elimination flow
* ``tactical_sim`` -> the auto-calculation-only Tactical Simulation flow
* ``frontline_trial`` -> the sweep-only Frontline Trial flow
* ``memory_storm`` -> the sweep-only Memory Storm flow
* ``backpack`` -> select a backpack, open its detail, or craft random-A

It is intentionally a plain CLI process so the GUI can stream its output and
can terminate it with the Stop button.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mecharashi.boss_raid import BossRaidAutomation, BossRaidConfig
from mecharashi.backpack_craft import (
    BackpackCraftAutomation,
    BackpackCraftConfig,
)
from mecharashi.backpack_data import backpack_item
from mecharashi.config import load_config
from mecharashi.console import configure_console_encoding
from mecharashi.frontline_trial import (
    FrontlineTrialAutomation,
    FrontlineTrialConfig,
)
from mecharashi.memory_storm import MemoryStormAutomation, MemoryStormConfig
from mecharashi.resolution import (
    RESOLUTION_KEYS,
    active_profile,
    set_active_profile,
)
from mecharashi.tactical_sim import TacticalSimAutomation, TacticalSimConfig
from mecharashi.task_model import (
    BOSS_BATTLE_RECORDS,
    BOSS_DROP_RANGES,
    BOSS_STAGE_NAMES,
    FRONTIER_CATEGORIES,
    FRONTIER_STAGES,
    FRONTIER_SWEEP_CONTENTS,
    MEMORY_MODES,
    TACTICAL_CHIP_COLORS,
    TACTICAL_CHIP_TYPES,
)
from mecharashi.win32 import find_game_window, get_client_size

LOGGER = logging.getLogger("mecharashi.tasks")


def _configure_logging() -> None:
    configure_console_encoding()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
        force=True,
    )


def run_login(
    config_path: Path, *, resolution: str, resize_enabled: bool
) -> int:
    """Invoke run.py's auto-login entry point in this process."""
    import run as login_entry  # local module at project root

    LOGGER.info("任务：开始游戏 / 自动登录")
    # run.py configures its own logger and returns a process-style status code.
    args = ["--config", str(config_path), "--resolution", resolution]
    if resize_enabled:
        args.append("--resize")
    return int(login_entry.main(args))


def _ensure_resolution(config_path: Path, profile) -> bool:
    config = load_config(config_path)
    paths = config.section("paths")
    window_cfg = config.section("window").get("game", {})
    try:
        window = find_game_window(
            config.resolve_path(paths["client_exe"]),
            title_contains=window_cfg.get("title_contains"),
            class_name=window_cfg.get("class_name"),
        )
    except (OSError, KeyError) as exc:
        LOGGER.error("检查游戏窗口分辨率失败: %s", exc)
        return False
    if window is None:
        LOGGER.error("没有找到游戏窗口，无法检查客户区分辨率")
        return False
    actual = get_client_size(window.hwnd)
    if actual != profile.size:
        LOGGER.error(
            "游戏客户区为 %dx%d，但当前分辨率档位为 %s（%dx%d）。"
            "请先勾选“开始游戏”并在“启用分辨率适配”下执行，"
            "或手动把客户区调整到该尺寸。",
            actual[0],
            actual[1],
            profile.key,
            profile.width,
            profile.height,
        )
        return False
    return True


def run_boss(
    entry: dict[str, Any],
    *,
    config_path: Path,
    debug_dir: Path,
) -> int:
    stage = str(entry.get("stage") or "")
    cfg = entry.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("首领剿灭缺少 config 配置")
    if stage not in BOSS_STAGE_NAMES:
        raise ValueError(f"未知的首领剿灭关卡: {stage}")
    record = str(cfg.get("battle_record", "01"))
    if record not in BOSS_BATTLE_RECORDS:
        raise ValueError(f"未知的作战记录: {record}")
    drop_range = str(cfg.get("drop_range", "drop_4"))
    if drop_range not in BOSS_DROP_RANGES:
        raise ValueError(f"未知的掉落范围: {drop_range}")

    config = load_config(config_path)
    template_root = active_profile().template_root()
    paths = config.section("paths")
    windows = config.section("window")
    game_window = windows.get("game", {})
    boss = BossRaidAutomation(
        game_exe=config.resolve_path(paths["client_exe"]),
        window_cfg=game_window,
        templates_dir=template_root,
        boss_templates_dir=template_root / "boss_raid",
        debug_dir=debug_dir,
    )
    boss_config = BossRaidConfig(
        stage=stage,
        count=int(cfg.get("count", 1)),
        use_tickets=bool(cfg.get("use_tickets", False)),
        use_stamina_potions=bool(cfg.get("use_stamina_potions", False)),
        battle_record=record,
        drop_range=drop_range,
    )
    LOGGER.info(
        "任务：首领剿灭 / 关卡=%s / 次数=%s / 作战记录=%s / 使用次数券=%s / 使用体力药=%s",
        boss_config.stage,
        boss_config.count,
        boss_config.battle_record,
        "是" if boss_config.use_tickets else "否",
        "是" if boss_config.use_stamina_potions else "否",
    )
    boss.run(boss_config)
    return 0


def run_tactical(
    entry: dict[str, Any],
    *,
    config_path: Path,
    debug_dir: Path,
) -> int:
    cfg = entry.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("战术模拟缺少 config 配置")
    chip_type = str(cfg.get("chip_type", "gamma_plus"))
    chip_color = str(cfg.get("chip_color", "red"))
    if chip_type not in TACTICAL_CHIP_TYPES:
        raise ValueError(f"未知的芯片类型: {chip_type}")
    if chip_color not in TACTICAL_CHIP_COLORS:
        raise ValueError(f"未知的芯片颜色: {chip_color}")

    config = load_config(config_path)
    template_root = active_profile().template_root()
    paths = config.section("paths")
    windows = config.section("window")
    game_window = windows.get("game", {})
    tactical = TacticalSimAutomation(
        game_exe=config.resolve_path(paths["client_exe"]),
        window_cfg=game_window,
        templates_dir=template_root,
        boss_templates_dir=template_root / "boss_raid",
        tactical_templates_dir=template_root / "tactical_sim",
        debug_dir=debug_dir,
    )
    tactical_config = TacticalSimConfig(
        chip_type=chip_type,
        chip_color=chip_color,
        count=int(cfg.get("count", 1)),
        use_tickets=bool(cfg.get("use_tickets", False)),
        use_stamina_potions=bool(cfg.get("use_stamina_potions", False)),
    )
    LOGGER.info(
        "任务：战术模拟 / 芯片=%s / 颜色=%s / 次数=%s / 使用次数券=%s / 使用体力药=%s",
        TACTICAL_CHIP_TYPES[chip_type]["label"],
        TACTICAL_CHIP_COLORS[chip_color]["label"],
        tactical_config.count,
        "是" if tactical_config.use_tickets else "否",
        "是" if tactical_config.use_stamina_potions else "否",
    )
    tactical.run(tactical_config)
    return 0


def run_frontline(
    entry: dict[str, Any],
    *,
    config_path: Path,
    debug_dir: Path,
) -> int:
    cfg = entry.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("前线试炼缺少 config 配置")
    category = str(cfg.get("category", "component"))
    if category not in FRONTIER_CATEGORIES:
        raise ValueError(f"未知的前线试炼类别: {category}")
    stage = str(cfg.get("stage", "chase_retreat"))
    if stage not in FRONTIER_CATEGORIES[category]["stages"]:
        raise ValueError(
            f"关卡“{stage}”不属于“{FRONTIER_CATEGORIES[category]['label']}”类别"
        )
    content = str(cfg.get("sweep_content", "comprehensive"))
    if content not in FRONTIER_SWEEP_CONTENTS:
        raise ValueError(f"未知的扫荡内容: {content}")

    config = load_config(config_path)
    template_root = active_profile().template_root()
    paths = config.section("paths")
    windows = config.section("window")
    game_window = windows.get("game", {})
    frontline = FrontlineTrialAutomation(
        game_exe=config.resolve_path(paths["client_exe"]),
        window_cfg=game_window,
        templates_dir=template_root,
        boss_templates_dir=template_root / "boss_raid",
        frontline_templates_dir=template_root / "frontline_trial",
        debug_dir=debug_dir,
    )
    frontline_config = FrontlineTrialConfig(
        category=category,
        stage=stage,
        sweep_content=content,
        count=int(cfg.get("count", 1)),
        use_tickets=bool(cfg.get("use_tickets", False)),
        use_stamina_potions=bool(cfg.get("use_stamina_potions", False)),
    )
    LOGGER.info(
        "任务：前线试炼 / 类别=%s / 关卡=%s / 扫荡内容=%s / 次数=%s / 使用次数券=%s / 使用体力药=%s",
        FRONTIER_CATEGORIES[category]["label"],
        FRONTIER_STAGES[stage]["label"],
        FRONTIER_SWEEP_CONTENTS[content]["label"],
        frontline_config.count,
        "是" if frontline_config.use_tickets else "否",
        "是" if frontline_config.use_stamina_potions else "否",
    )
    frontline.run(frontline_config)
    return 0


def run_memory(
    entry: dict[str, Any],
    *,
    config_path: Path,
    debug_dir: Path,
) -> int:
    cfg = entry.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("记忆风暴缺少 config 配置")
    mode = str(cfg.get("mode", "storm"))
    if mode not in MEMORY_MODES:
        raise ValueError(f"未知的记忆风暴模式: {mode}")

    config = load_config(config_path)
    template_root = active_profile().template_root()
    paths = config.section("paths")
    windows = config.section("window")
    game_window = windows.get("game", {})
    memory = MemoryStormAutomation(
        game_exe=config.resolve_path(paths["client_exe"]),
        window_cfg=game_window,
        templates_dir=template_root,
        boss_templates_dir=template_root / "boss_raid",
        memory_templates_dir=template_root / "memory_storm",
        debug_dir=debug_dir,
    )
    memory_config = MemoryStormConfig(
        mode=mode,
        count=int(cfg.get("count", 1)),
        use_stamina_potions=bool(cfg.get("use_stamina_potions", False)),
    )
    LOGGER.info(
        "任务：记忆风暴 / 模式=%s / 次数=%s / 使用体力药=%s",
        MEMORY_MODES[mode]["label"],
        memory_config.count,
        "是" if memory_config.use_stamina_potions else "否",
    )
    memory.run(memory_config)
    return 0


def run_backpack(
    entry: dict[str, Any],
    *,
    config_path: Path,
    debug_dir: Path,
) -> int:
    cfg = entry.get("config")
    if not isinstance(cfg, dict):
        raise ValueError("背包制作缺少 config 配置")
    category = str(cfg.get("category", "basic"))
    target = str(cfg.get("target", "basic_random_a"))
    try:
        category_info, item_info, _index = backpack_item(category, target)
    except KeyError as exc:
        raise ValueError(str(exc)) from exc

    config = load_config(config_path)
    template_root = active_profile().template_root()
    paths = config.section("paths")
    windows = config.section("window")
    game_window = windows.get("game", {})
    backpack = BackpackCraftAutomation(
        game_exe=config.resolve_path(paths["client_exe"]),
        window_cfg=game_window,
        templates_dir=template_root,
        boss_templates_dir=template_root / "boss_raid",
        backpack_templates_dir=template_root / "backpack_craft",
        debug_dir=debug_dir,
    )
    backpack_config = BackpackCraftConfig(
        category=category,
        target=target,
        count=int(cfg.get("count", 1)),
        craft=bool(cfg.get("craft", target == "basic_random_a")),
    )
    LOGGER.info(
        "任务：背包制作 / 分类=%s / 目标=%s / 次数=%s / 实际制作=%s",
        category_info["label"],
        item_info["list_name"],
        backpack_config.count,
        "是" if backpack_config.craft and target == "basic_random_a" else "否（仅详情校验）",
    )
    backpack.run(backpack_config)
    return 0


def main(argv: list[str] | None = None) -> int:
    _configure_logging()
    parser = argparse.ArgumentParser(description="钢岚任务队列执行器")
    parser.add_argument(
        "--queue",
        default=str(PROJECT_ROOT / "task_queue.json"),
        help="任务队列文件（默认项目目录下的 task_queue.json）",
    )
    parser.add_argument(
        "--config",
        default=str(PROJECT_ROOT / "config.json"),
        help="自动化配置文件",
    )
    args = parser.parse_args(argv)

    queue_path = Path(args.queue)
    config_path = Path(args.config)
    if not queue_path.is_file():
        LOGGER.error("找不到任务队列文件: %s", queue_path)
        return 2
    try:
        payload = json.loads(queue_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        LOGGER.error("读取任务队列失败: %s", exc)
        return 2
    tasks = payload.get("tasks", []) if isinstance(payload, dict) else []
    if not isinstance(tasks, list):
        LOGGER.error("任务队列格式错误")
        return 2
    requested_resolution = str(
        payload.get("resolution", "2560x1351")
        if isinstance(payload, dict)
        else "2560x1351"
    )
    if requested_resolution not in RESOLUTION_KEYS:
        LOGGER.error("未知分辨率档位: %s", requested_resolution)
        return 2
    resolution_enabled = bool(
        payload.get("resolution_enabled", True)
        if isinstance(payload, dict)
        else True
    )
    resolution_key = requested_resolution if resolution_enabled else "2560x1351"
    resize_enabled = resolution_enabled
    profile = set_active_profile(resolution_key)
    LOGGER.info(
        "全局分辨率: %s（%dx%d）%s",
        resolution_key,
        profile.width,
        profile.height,
        (
            f"，开始游戏时将调整窗口（选择={requested_resolution}）"
            if resize_enabled
            else "，分辨率适配已关闭"
        ),
    )

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    boss_debug_dir = PROJECT_ROOT / "artifacts" / "boss" / timestamp
    tactical_debug_dir = PROJECT_ROOT / "artifacts" / "tactical" / timestamp
    frontline_debug_dir = PROJECT_ROOT / "artifacts" / "frontline" / timestamp
    memory_debug_dir = PROJECT_ROOT / "artifacts" / "memory" / timestamp
    backpack_debug_dir = PROJECT_ROOT / "artifacts" / "backpack" / timestamp
    failed = False

    for entry in tasks:
        if not isinstance(entry, dict):
            continue
        task_id = str(entry.get("id", ""))
        label = str(entry.get("label", task_id))
        implemented = bool(entry.get("implemented", False))
        if not implemented:
            LOGGER.warning("任务“%s”的执行器尚未接入，已跳过", label)
            continue
        try:
            if task_id == "start_game":
                code = run_login(
                    config_path,
                    resolution=resolution_key,
                    resize_enabled=resize_enabled,
                )
                if code != 0:
                    LOGGER.error("“开始游戏”任务失败，停止后续任务")
                    failed = True
                    break
            elif task_id == "boss_raid":
                if not _ensure_resolution(config_path, profile):
                    failed = True
                    break
                code = run_boss(
                    entry, config_path=config_path, debug_dir=boss_debug_dir
                )
                if code != 0:
                    LOGGER.error("“首领剿灭”任务失败，停止后续任务")
                    failed = True
                    break
            elif task_id == "tactical_sim":
                if not _ensure_resolution(config_path, profile):
                    failed = True
                    break
                code = run_tactical(
                    entry,
                    config_path=config_path,
                    debug_dir=tactical_debug_dir,
                )
                if code != 0:
                    LOGGER.error("“战术模拟”任务失败，停止后续任务")
                    failed = True
                    break
            elif task_id == "frontline_trial":
                if not _ensure_resolution(config_path, profile):
                    failed = True
                    break
                code = run_frontline(
                    entry,
                    config_path=config_path,
                    debug_dir=frontline_debug_dir,
                )
                if code != 0:
                    LOGGER.error("“前线试炼”任务失败，停止后续任务")
                    failed = True
                    break
            elif task_id == "memory_storm":
                if not _ensure_resolution(config_path, profile):
                    failed = True
                    break
                code = run_memory(
                    entry,
                    config_path=config_path,
                    debug_dir=memory_debug_dir,
                )
                if code != 0:
                    LOGGER.error("“记忆风暴”任务失败，停止后续任务")
                    failed = True
                    break
            elif task_id == "backpack":
                if not _ensure_resolution(config_path, profile):
                    failed = True
                    break
                code = run_backpack(
                    entry,
                    config_path=config_path,
                    debug_dir=backpack_debug_dir,
                )
                if code != 0:
                    LOGGER.error("“背包制作”任务失败，停止后续任务")
                    failed = True
                    break
            else:
                LOGGER.warning("未知任务“%s”，已跳过", label)
        except Exception as exc:  # noqa: BLE001 - top-level task guard
            LOGGER.exception("任务“%s”异常退出: %s", label, exc)
            failed = True
            break

    if failed:
        LOGGER.error("任务队列执行未完成")
        return 1
    LOGGER.info("任务队列执行完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
