"""Capture the game or launcher window for template calibration.

Examples:
    python tools/capture_window.py --target game
    python tools/capture_window.py --target game --crop 1080 965 1460 1095 \\
        --save-template title_enter
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mecharashi.capture import capture_client
from mecharashi.config import load_config
from mecharashi.console import configure_console_encoding
from mecharashi.win32 import find_game_window, find_window_by_title


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="截取钢岚游戏/启动器客户区画面")
    parser.add_argument(
        "--config",
        default=str(PROJECT_ROOT / "config.json"),
        help="配置文件路径",
    )
    parser.add_argument(
        "--target",
        choices=["game", "launcher"],
        default="game",
        help="截取游戏窗口还是官方启动器",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="截图保存路径（默认 artifacts/calibration-<target>.png）",
    )
    parser.add_argument(
        "--crop",
        nargs=4,
        type=int,
        metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
        help="额外裁剪客户区的矩形（客户区坐标）",
    )
    parser.add_argument(
        "--crop-out",
        default=None,
        help="裁剪图保存路径；默认 artifacts/crop-<target>.png",
    )
    parser.add_argument(
        "--save-template",
        default=None,
        help="把裁剪图保存为 templates/<名字>.png（需要 --crop）",
    )
    return parser.parse_args()


def main() -> int:
    configure_console_encoding()
    args = parse_args()
    config = load_config(args.config)
    paths = config.section("paths")

    if args.target == "game":
        window = find_game_window(
            config.resolve_path(paths["client_exe"]),
            title_contains=config.section("window").get("game", {}).get("title_contains"),
            class_name=config.section("window").get("game", {}).get("class_name"),
        )
        prefer = str(
            config.section("automation").get("capture", {}).get("game", "auto")
        )
    else:
        title = config.section("window").get("launcher", {}).get("title_contains", "")
        window = find_window_by_title(title) if title else None
        prefer = str(
            config.section("automation").get("capture", {}).get("launcher", "screen")
        )

    if window is None:
        print(f"没有找到 {args.target} 窗口。请先运行游戏或启动器。")
        return 1

    image = capture_client(window.hwnd, prefer=prefer)
    out = Path(args.out) if args.out else (
        PROJECT_ROOT / "artifacts" / f"calibration-{args.target}.png"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out)
    print(f"窗口: {window.title!r}  客户区={image.size}")
    print(f"截图: {out}")

    if args.crop:
        left, top, right, bottom = args.crop
        crop = image.crop((left, top, right, bottom))
        crop_out = Path(args.crop_out) if args.crop_out else (
            PROJECT_ROOT / "artifacts" / f"crop-{args.target}.png"
        )
        crop_out.parent.mkdir(parents=True, exist_ok=True)
        crop.save(crop_out)
        print(f"裁剪: {crop.size} -> {crop_out}")
        if args.save_template:
            template_path = config.template_dir() / f"{args.save_template}.png"
            template_path.parent.mkdir(parents=True, exist_ok=True)
            crop.save(template_path)
            print(f"模板: {template_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
