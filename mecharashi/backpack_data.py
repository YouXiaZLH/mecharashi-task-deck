"""Read-only access to the collected backpack crafting catalog."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = PROJECT_ROOT / "backpacks" / "catalog.json"

DEFAULT_BACKPACK_CATEGORY = "basic"
DEFAULT_BACKPACK_TARGET = "basic_random_a"
BACKPACK_RANDOM_A_TARGET = "basic_random_a"

# The material grid shown on the random-A backpack page.  The order is the
# game's 4x3 grid (top-left -> bottom-right).  The Chinese labels are what
# the game shows on the material tiles.
BACKPACK_MATERIAL_LABELS = (
    "命中",
    "回避",
    "暴击",
    "暴伤",
    "护甲",
    "增伤",
    "再攻击",
    "追击",
    "警戒",
    "首攻",
    "反击",
    "弹道",
)
BACKPACK_MATERIAL_SLOTS = 4


def load_backpack_catalog(path: str | Path = CATALOG_PATH) -> dict[str, Any]:
    catalog_path = Path(path)
    try:
        payload = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"读取背包目录失败: {catalog_path}: {exc}") from exc
    categories = payload.get("categories") if isinstance(payload, dict) else None
    if not isinstance(categories, list) or not categories:
        raise RuntimeError(f"背包目录格式错误: {catalog_path}")
    return payload


def backpack_categories(
    catalog: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    payload = catalog or load_backpack_catalog()
    return list(payload["categories"])


def backpack_category(
    key: str, catalog: dict[str, Any] | None = None
) -> dict[str, Any]:
    for category in backpack_categories(catalog):
        if category.get("key") == key:
            return category
    raise KeyError(f"未知的背包分类: {key}")


def backpack_items(
    category_key: str, catalog: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    return list(backpack_category(category_key, catalog)["items"])


def backpack_item(
    category_key: str,
    target_id: str,
    catalog: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], int]:
    category = backpack_category(category_key, catalog)
    for index, item in enumerate(category["items"]):
        if item.get("id") == target_id:
            return category, item, index
    raise KeyError(f"分类“{category['label']}”中没有背包: {target_id}")


def normalize_backpack_selection(
    category_key: str,
    target_id: str,
    catalog: dict[str, Any] | None = None,
) -> tuple[str, str]:
    categories = backpack_categories(catalog)
    category = next(
        (entry for entry in categories if entry.get("key") == category_key),
        None,
    )
    if category is None:
        category = categories[0]
    target = next(
        (entry for entry in category["items"] if entry.get("id") == target_id),
        None,
    )
    if target is None:
        target = category["items"][0]
    return str(category["key"]), str(target["id"])


def backpack_selection_label(
    category_key: str,
    target_id: str,
    catalog: dict[str, Any] | None = None,
) -> str:
    category, item, _index = backpack_item(category_key, target_id, catalog)
    return f"{category['label']} / {item['list_name']}"


def backpack_target_positions(
    category_key: str,
    target_id: str,
    catalog: dict[str, Any] | None = None,
) -> tuple[int, int, str]:
    """Return (list index, category item count, list name)."""
    _category, item, index = backpack_item(category_key, target_id, catalog)
    category = backpack_category(category_key, catalog)
    return index, len(category["items"]), str(item["list_name"])
