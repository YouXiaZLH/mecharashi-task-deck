"""Task catalogue, stage settings and persistent GUI state."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .backpack_data import (
    DEFAULT_BACKPACK_CATEGORY,
    DEFAULT_BACKPACK_TARGET,
    normalize_backpack_selection,
    backpack_selection_label,
)
from .resolution import RESOLUTION_KEYS

LOGGER = logging.getLogger("mecharashi.gui")

DEFAULT_STAGE = "自动选择"
DEFAULT_PRESETS = (DEFAULT_STAGE, "当前关卡")

BOSS_CROSSROAD_STAGE = "十字路往事"
BOSS_STAGE_NAMES = (
    "灰烬重燃",
    "消逝的光芒",
    "野蛮生长",
    "最长的一天",
    "世界的尽头",
    "鹰巢行动",
    "暴力法则",
    "远在河对岸",
    "代号：夜莺",
    "星辰交汇之际",
    "风暴自海而来",
    "阴影之下",
    "卷土重来",
    "迷雾重重",
    "各怀鬼胎",
    "新星爆发",
    BOSS_CROSSROAD_STAGE,
)

# The four drop-range rows in the order shown by the game.
BOSS_DROP_RANGES: dict[str, dict[str, str]] = {
    "drop_1": {"label": "1-3", "icon": "drop_range_1.png", "game_label": "DX 1-3"},
    "drop_2": {"label": "1-3", "icon": "drop_range_2.png", "game_label": "F 1-3"},
    "drop_3": {"label": "1-3", "icon": "drop_range_3.png", "game_label": "Y 1-3"},
    "drop_4": {"label": "4-6", "icon": "drop_range_4.png", "game_label": "Y 4-6"},
}
BOSS_DROP_RANGE_ORDER = ("drop_1", "drop_2", "drop_3", "drop_4")
BOSS_BATTLE_RECORDS = ("01", "02", "03")
DEFAULT_BOSS_DROP_RANGE = "drop_4"
DEFAULT_BOSS_RECORD = "01"

# Tactical Simulation auto-calculation choices, in game-display order.
TACTICAL_CHIP_TYPES: dict[str, dict[str, str]] = {
    "gamma_plus": {
        "label": "γ+芯片演算",
        "short": "γ+",
        "icon": "tactical_type_gamma_plus.png",
    },
    "gamma": {
        "label": "γ芯片演算",
        "short": "γ",
        "icon": "tactical_type_gamma.png",
    },
    "beta": {
        "label": "β芯片演算",
        "short": "β",
        "icon": "tactical_type_beta.png",
    },
    "alpha": {
        "label": "α芯片演算",
        "short": "α",
        "icon": "tactical_type_alpha.png",
    },
}
TACTICAL_CHIP_COLORS: dict[str, dict[str, str]] = {
    "red": {
        "label": "红色芯片",
        "short": "红",
        "icon": "tactical_color_red.png",
    },
    "blue": {
        "label": "蓝色芯片",
        "short": "蓝",
        "icon": "tactical_color_blue.png",
    },
    "yellow": {
        "label": "黄色芯片",
        "short": "黄",
        "icon": "tactical_color_yellow.png",
    },
}
TACTICAL_CHIP_TYPE_ORDER = ("gamma_plus", "gamma", "beta", "alpha")
TACTICAL_CHIP_COLOR_ORDER = ("red", "blue", "yellow")
DEFAULT_TACTICAL_CHIP_TYPE = "gamma_plus"
DEFAULT_TACTICAL_CHIP_COLOR = "red"

# Frontline Trial categories, stages and sweep contents, in game-display order.
FRONTIER_STAGES: dict[str, dict[str, str]] = {
    "chase_retreat": {"label": "追歼退却"},
    "beach_landing": {"label": "抢滩登陆"},
    "tiger_swallow": {"label": "驱虎吞狼"},
    "step_hardship": {"label": "举步维艰"},
    "chase_north": {"label": "追奔逐北"},
    "contest": {"label": "你争我夺"},
    "prepare_rain": {"label": "未雨绸缪"},
    "past_reappear": {"label": "旧日重现"},
    "persist": {"label": "坚持不懈"},
    "block_east": {"label": "东拦西阻"},
    "life_death": {"label": "生死与共"},
    "escape_fail": {"label": "插翅难逃"},
    "care_lose": {"label": "顾此失彼"},
    "dawn_moment": {"label": "破晓时刻"},
    "dawn_light": {"label": "黎明曙光"},
}
FRONTIER_CATEGORIES: dict[str, dict[str, Any]] = {
    "component": {
        "label": "组件获取",
        "stages": (
            "chase_retreat",
            "beach_landing",
            "tiger_swallow",
            "step_hardship",
            "chase_north",
            "contest",
            "prepare_rain",
            "past_reappear",
            "persist",
            "block_east",
        ),
    },
    "base": {
        "label": "基体搜寻",
        "stages": (
            "life_death",
            "escape_fail",
            "care_lose",
            "dawn_moment",
            "dawn_light",
        ),
    },
}
FRONTIER_CATEGORY_ORDER = ("component", "base")
FRONTIER_SWEEP_CONTENTS: dict[str, dict[str, str]] = {
    "comprehensive": {
        "label": "综合组件寻获",
        "icon": "frontline_content_comprehensive.png",
    },
    "light": {
        "label": "轻型组件寻获",
        "icon": "frontline_content_light.png",
    },
    "medium": {
        "label": "中型组件寻获",
        "icon": "frontline_content_medium.png",
    },
    "heavy": {
        "label": "重型组件寻获",
        "icon": "frontline_content_heavy.png",
    },
}
FRONTIER_SWEEP_CONTENT_ORDER = (
    "comprehensive",
    "light",
    "medium",
    "heavy",
)
DEFAULT_FRONTIER_CATEGORY = "component"
DEFAULT_FRONTIER_STAGE = "chase_retreat"
DEFAULT_FRONTIER_SWEEP_CONTENT = "comprehensive"

# Memory Storm outer mode entries.  The "联军特训" entry has inner 常规/无尽
# rows in the game; this automation deliberately only uses the outer entries.
MEMORY_MODES: dict[str, dict[str, str]] = {
    "union": {"label": "联军特训"},
    "hunter": {"label": "猎者考验"},
    "legacy": {"label": "遗产之境"},
    "storm": {"label": "风暴阴影"},
}
MEMORY_MODE_ORDER = ("union", "hunter", "legacy", "storm")
DEFAULT_MEMORY_MODE = "storm"


@dataclass(frozen=True)
class TaskSpec:
    id: str
    number: int
    label: str
    short_description: str
    description: str
    has_stage: bool
    implemented: bool
    stage_placeholder: str = "输入游戏内显示的关卡名称"


TASKS: dict[str, TaskSpec] = {
    "start_game": TaskSpec(
        id="start_game",
        number=1,
        label="开始游戏",
        short_description="启动客户端并自动登录",
        description="启动游戏客户端，识别标题界面和公告弹窗，自动登录并停留到主界面。",
        has_stage=False,
        implemented=True,
    ),
    "boss_raid": TaskSpec(
        id="boss_raid",
        number=2,
        label="首领剿灭",
        short_description="首领关卡 · 自动扫荡",
        description="进入首领剿灭，只执行扫荡（不进入战斗），支持次数券、体力药、作战记录和十字路往事掉落范围。",
        has_stage=True,
        implemented=True,
        stage_placeholder="选择首领关卡",
    ),
    "tactical_sim": TaskSpec(
        id="tactical_sim",
        number=3,
        label="战术模拟",
        short_description="芯片副本 · 自动演算",
        description="进入战术模拟的自动演算，选择芯片类型和颜色后执行，支持次数券和体力药。",
        has_stage=True,
        implemented=True,
        stage_placeholder="选择芯片类型和颜色",
    ),
    "frontline_trial": TaskSpec(
        id="frontline_trial",
        number=4,
        label="前线试炼",
        short_description="强化材料 · 自动扫荡",
        description="进入前线试炼，选择组件获取/基体搜寻和关卡，只执行扫荡（不进入战斗），支持扫荡内容、次数券和体力药。",
        has_stage=True,
        implemented=True,
        stage_placeholder="选择试炼关卡",
    ),
    "memory_storm": TaskSpec(
        id="memory_storm",
        number=5,
        label="记忆风暴",
        short_description="机兵部件 · 自动扫荡",
        description="进入记忆风暴，只选择最外层模式（联军特训/猎者考验/遗产之境/风暴阴影），只执行扫荡（不进入战斗），支持执行次数和体力药。",
        has_stage=True,
        implemented=True,
        stage_placeholder="选择记忆风暴模式",
    ),
    "backpack": TaskSpec(
        id="backpack",
        number=6,
        label="背包制作",
        short_description="随机A级背包 · 自动选材制作",
        description=(
            "进入车间→背包制作，选择随机A级背包，读取材料剩余数量，"
            "按从多到少自动填满 4 个材料格并点击“制作”，处理“获得道具”界面；"
            "支持制作次数，材料不足时停止。其他背包仍只打开详情校验。"
        ),
        has_stage=True,
        implemented=True,
        stage_placeholder="选择背包分类和条目",
    ),
}

TASK_LIST: list[TaskSpec] = [TASKS[task_id] for task_id in TASKS]
STAGE_TASKS: list[TaskSpec] = [task for task in TASK_LIST if task.has_stage]


class GuiState:
    """Mutable selection state persisted in ``gui_state.json``."""

    VERSION = 8

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.enabled: dict[str, bool] = {
            task.id: task.id == "start_game" for task in TASK_LIST
        }
        self.stages: dict[str, str] = {
            task.id: DEFAULT_STAGE for task in STAGE_TASKS
        }
        self.stages["boss_raid"] = BOSS_CROSSROAD_STAGE
        self.boss_raid: dict[str, Any] = {
            "count": 1,
            "use_tickets": False,
            "use_stamina_potions": False,
            "battle_record": DEFAULT_BOSS_RECORD,
            "drop_range": DEFAULT_BOSS_DROP_RANGE,
        }
        self.tactical_sim: dict[str, Any] = {
            "count": 1,
            "use_tickets": False,
            "use_stamina_potions": False,
            "chip_type": DEFAULT_TACTICAL_CHIP_TYPE,
            "chip_color": DEFAULT_TACTICAL_CHIP_COLOR,
        }
        self.frontline_trial: dict[str, Any] = {
            "count": 1,
            "use_tickets": False,
            "use_stamina_potions": False,
            "category": DEFAULT_FRONTIER_CATEGORY,
            "stage": DEFAULT_FRONTIER_STAGE,
            "sweep_content": DEFAULT_FRONTIER_SWEEP_CONTENT,
        }
        self.memory_storm: dict[str, Any] = {
            "count": 1,
            "use_stamina_potions": False,
            "mode": DEFAULT_MEMORY_MODE,
        }
        self.backpack: dict[str, Any] = {
            "category": DEFAULT_BACKPACK_CATEGORY,
            "target": DEFAULT_BACKPACK_TARGET,
            "count": 1,
            "craft": True,
        }
        self.stages["backpack"] = backpack_selection_label(
            self.backpack["category"], self.backpack["target"]
        )
        self.presets: dict[str, list[str]] = {
            task.id: list(DEFAULT_PRESETS) for task in STAGE_TASKS
        }
        self.selected_task = "start_game"
        self.window_geometry = ""
        self.resolution = "2560x1351"
        self.resolution_enabled = True
        self.load()

    # -- persistence -------------------------------------------------------

    def load(self) -> None:
        if not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            LOGGER.warning("读取界面状态失败，将使用默认值: %s", exc)
            return
        if not isinstance(payload, dict):
            return

        enabled = payload.get("enabled", {})
        if isinstance(enabled, dict):
            for task in TASK_LIST:
                if task.id in enabled:
                    self.enabled[task.id] = bool(enabled[task.id])

        stages = payload.get("stages", {})
        if isinstance(stages, dict):
            for task in STAGE_TASKS:
                value = stages.get(task.id)
                if isinstance(value, str) and value.strip():
                    self.stages[task.id] = value.strip()
        # The old GUI stored the generic "自动选择" placeholder for boss_raid.
        if self.stages.get("boss_raid") not in BOSS_STAGE_NAMES:
            self.stages["boss_raid"] = BOSS_CROSSROAD_STAGE

        boss_payload = payload.get("boss_raid", {})
        if isinstance(boss_payload, dict):
            count = boss_payload.get("count", 1)
            if isinstance(count, (int, float)) and not isinstance(count, bool):
                self.boss_raid["count"] = max(1, min(999, int(count)))
            self.boss_raid["use_tickets"] = bool(
                boss_payload.get("use_tickets", False)
            )
            self.boss_raid["use_stamina_potions"] = bool(
                boss_payload.get("use_stamina_potions", False)
            )
            record = str(boss_payload.get("battle_record", DEFAULT_BOSS_RECORD))
            self.boss_raid["battle_record"] = (
                record if record in BOSS_BATTLE_RECORDS else DEFAULT_BOSS_RECORD
            )
            drop_range = str(
                boss_payload.get("drop_range", DEFAULT_BOSS_DROP_RANGE)
            )
            self.boss_raid["drop_range"] = (
                drop_range
                if drop_range in BOSS_DROP_RANGES
                else DEFAULT_BOSS_DROP_RANGE
            )

        tactical_payload = payload.get("tactical_sim", {})
        if isinstance(tactical_payload, dict):
            tactical_count = tactical_payload.get("count", 1)
            if isinstance(tactical_count, (int, float)) and not isinstance(
                tactical_count, bool
            ):
                self.tactical_sim["count"] = max(
                    1, min(999, int(tactical_count))
                )
            self.tactical_sim["use_tickets"] = bool(
                tactical_payload.get("use_tickets", False)
            )
            self.tactical_sim["use_stamina_potions"] = bool(
                tactical_payload.get("use_stamina_potions", False)
            )
            chip_type = str(
                tactical_payload.get(
                    "chip_type", DEFAULT_TACTICAL_CHIP_TYPE
                )
            )
            self.tactical_sim["chip_type"] = (
                chip_type
                if chip_type in TACTICAL_CHIP_TYPES
                else DEFAULT_TACTICAL_CHIP_TYPE
            )
            chip_color = str(
                tactical_payload.get(
                    "chip_color", DEFAULT_TACTICAL_CHIP_COLOR
                )
            )
            self.tactical_sim["chip_color"] = (
                chip_color
                if chip_color in TACTICAL_CHIP_COLORS
                else DEFAULT_TACTICAL_CHIP_COLOR
            )

        frontline_payload = payload.get("frontline_trial", {})
        if isinstance(frontline_payload, dict):
            frontline_count = frontline_payload.get("count", 1)
            if isinstance(frontline_count, (int, float)) and not isinstance(
                frontline_count, bool
            ):
                self.frontline_trial["count"] = max(
                    1, min(999, int(frontline_count))
                )
            self.frontline_trial["use_tickets"] = bool(
                frontline_payload.get("use_tickets", False)
            )
            self.frontline_trial["use_stamina_potions"] = bool(
                frontline_payload.get("use_stamina_potions", False)
            )
            category = str(
                frontline_payload.get(
                    "category", DEFAULT_FRONTIER_CATEGORY
                )
            )
            if category not in FRONTIER_CATEGORIES:
                category = DEFAULT_FRONTIER_CATEGORY
            self.frontline_trial["category"] = category
            stage = str(
                frontline_payload.get("stage", DEFAULT_FRONTIER_STAGE)
            )
            valid_stages = FRONTIER_CATEGORIES[category]["stages"]
            self.frontline_trial["stage"] = (
                stage if stage in valid_stages else valid_stages[0]
            )
            content = str(
                frontline_payload.get(
                    "sweep_content", DEFAULT_FRONTIER_SWEEP_CONTENT
                )
            )
            self.frontline_trial["sweep_content"] = (
                content
                if content in FRONTIER_SWEEP_CONTENTS
                else DEFAULT_FRONTIER_SWEEP_CONTENT
            )

        memory_payload = payload.get("memory_storm", {})
        if isinstance(memory_payload, dict):
            memory_count = memory_payload.get("count", 1)
            if isinstance(memory_count, (int, float)) and not isinstance(
                memory_count, bool
            ):
                self.memory_storm["count"] = max(
                    1, min(999, int(memory_count))
                )
            self.memory_storm["use_stamina_potions"] = bool(
                memory_payload.get("use_stamina_potions", False)
            )
            mode = str(memory_payload.get("mode", DEFAULT_MEMORY_MODE))
            self.memory_storm["mode"] = (
                mode if mode in MEMORY_MODES else DEFAULT_MEMORY_MODE
            )

        backpack_payload = payload.get("backpack", {})
        if isinstance(backpack_payload, dict):
            category, target = normalize_backpack_selection(
                str(backpack_payload.get("category", DEFAULT_BACKPACK_CATEGORY)),
                str(backpack_payload.get("target", DEFAULT_BACKPACK_TARGET)),
            )
            self.backpack["category"] = category
            self.backpack["target"] = target
            count = backpack_payload.get("count", 1)
            if isinstance(count, (int, float)) and not isinstance(count, bool):
                self.backpack["count"] = max(1, min(999, int(count)))
            self.backpack["craft"] = bool(backpack_payload.get("craft", True))
            self.stages["backpack"] = backpack_selection_label(category, target)

        presets = payload.get("presets", {})
        if isinstance(presets, dict):
            for task in STAGE_TASKS:
                values = presets.get(task.id)
                if not isinstance(values, list):
                    continue
                cleaned = _clean_presets(values, self.stages[task.id])
                if cleaned:
                    self.presets[task.id] = cleaned

        selected = payload.get("selected_task")
        if isinstance(selected, str) and selected in TASKS:
            self.selected_task = selected
        geometry = payload.get("window_geometry")
        if isinstance(geometry, str):
            self.window_geometry = geometry
        resolution = payload.get("resolution")
        if isinstance(resolution, str) and resolution in RESOLUTION_KEYS:
            self.resolution = resolution
        resolution_enabled = payload.get("resolution_enabled")
        if isinstance(resolution_enabled, bool):
            self.resolution_enabled = resolution_enabled

    def save(self) -> None:
        payload: dict[str, Any] = {
            "version": self.VERSION,
            "window_geometry": self.window_geometry,
            "selected_task": self.selected_task,
            "resolution": self.resolution,
            "resolution_enabled": self.resolution_enabled,
            "enabled": self.enabled,
            "stages": self.stages,
            "boss_raid": self.boss_raid,
            "tactical_sim": self.tactical_sim,
            "frontline_trial": self.frontline_trial,
            "memory_storm": self.memory_storm,
            "backpack": self.backpack,
            "presets": self.presets,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(self.path)

    # -- state changes -----------------------------------------------------

    def set_enabled(self, task_id: str, enabled: bool) -> None:
        if task_id not in TASKS:
            return
        self.enabled[task_id] = bool(enabled)

    def set_stage(self, task_id: str, stage: str) -> str:
        if task_id not in TASKS or not TASKS[task_id].has_stage:
            return ""
        value = stage.strip() or DEFAULT_STAGE
        if task_id == "boss_raid" and value not in BOSS_STAGE_NAMES:
            value = BOSS_CROSSROAD_STAGE
        self.stages[task_id] = value
        if value not in self.presets[task_id]:
            self.presets[task_id].append(value)
        return value

    def add_preset(self, task_id: str, stage: str) -> str:
        if task_id not in TASKS or not TASKS[task_id].has_stage:
            return ""
        value = stage.strip()
        if value and value not in self.presets[task_id]:
            self.presets[task_id].append(value)
        return value

    def enabled_tasks(self) -> list[TaskSpec]:
        return [task for task in TASK_LIST if self.enabled.get(task.id)]

    def selected_spec(self) -> TaskSpec:
        return TASKS.get(self.selected_task, TASKS["start_game"])

    def queue_payload(self) -> dict[str, Any]:
        tasks: list[dict[str, Any]] = []
        for task in self.enabled_tasks():
            entry: dict[str, Any] = {
                "id": task.id,
                "number": task.number,
                "label": task.label,
                "stage": (
                    None
                    if task.id == "tactical_sim"
                    else (
                        FRONTIER_STAGES[self.frontline_trial["stage"]]["label"]
                        if task.id == "frontline_trial"
                        else (
                            MEMORY_MODES[self.memory_storm["mode"]]["label"]
                            if task.id == "memory_storm"
                            else self.stages.get(task.id)
                        )
                    )
                ),
                "implemented": task.implemented,
            }
            if task.id == "boss_raid":
                entry["config"] = {
                    "count": int(self.boss_raid["count"]),
                    "use_tickets": bool(self.boss_raid["use_tickets"]),
                    "use_stamina_potions": bool(
                        self.boss_raid["use_stamina_potions"]
                    ),
                    "battle_record": self.boss_raid["battle_record"],
                    "drop_range": self.boss_raid["drop_range"],
                }
            elif task.id == "tactical_sim":
                entry["config"] = {
                    "count": int(self.tactical_sim["count"]),
                    "use_tickets": bool(
                        self.tactical_sim["use_tickets"]
                    ),
                    "use_stamina_potions": bool(
                        self.tactical_sim["use_stamina_potions"]
                    ),
                    "chip_type": self.tactical_sim["chip_type"],
                    "chip_color": self.tactical_sim["chip_color"],
                }
            elif task.id == "frontline_trial":
                entry["config"] = {
                    "count": int(self.frontline_trial["count"]),
                    "use_tickets": bool(
                        self.frontline_trial["use_tickets"]
                    ),
                    "use_stamina_potions": bool(
                        self.frontline_trial["use_stamina_potions"]
                    ),
                    "category": self.frontline_trial["category"],
                    "stage": self.frontline_trial["stage"],
                    "sweep_content": self.frontline_trial["sweep_content"],
                }
            elif task.id == "memory_storm":
                entry["config"] = {
                    "count": int(self.memory_storm["count"]),
                    "use_stamina_potions": bool(
                        self.memory_storm["use_stamina_potions"]
                    ),
                    "mode": self.memory_storm["mode"],
                }
            elif task.id == "backpack":
                entry["config"] = {
                    "category": self.backpack["category"],
                    "target": self.backpack["target"],
                    "count": int(self.backpack["count"]),
                    "craft": bool(self.backpack.get("craft", True)),
                }
            tasks.append(entry)
        return {
            "resolution": self.resolution,
            "resolution_enabled": self.resolution_enabled,
            "tasks": tasks,
        }


def _clean_presets(values: list[Any], current: str) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        if isinstance(value, str):
            text = value.strip()
            if text and text not in cleaned:
                cleaned.append(text)
    if current not in cleaned:
        cleaned.append(current)
    return cleaned
