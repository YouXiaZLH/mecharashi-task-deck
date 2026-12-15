"""Choose the Mecharashi installation used by this portable copy."""

from __future__ import annotations

import json
import sys
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().with_name("config.json")


def derive_game_paths(exe_path: Path) -> tuple[Path, Path]:
    exe = exe_path.expanduser().resolve()
    if not exe.is_file():
        raise FileNotFoundError(f"找不到文件: {exe}")
    if exe.name.lower() != "mecharashi.exe":
        raise ValueError("请选择客户端文件 Mecharashi.exe")
    if exe.parent.name.lower() == "client":
        root = exe.parent.parent
    else:
        root = exe.parent
    client_exe = root / "client" / "Mecharashi.exe"
    if not client_exe.is_file():
        client_exe = exe
    return root, client_exe


def update_config(exe_path: Path, config_path: Path = CONFIG_PATH) -> dict:
    root, client_exe = derive_game_paths(exe_path)
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("config.json 格式错误")
    paths = payload.setdefault("paths", {})
    if not isinstance(paths, dict):
        raise ValueError("config.json 的 paths 字段格式错误")
    paths["root"] = str(root)
    paths["client_exe"] = str(client_exe)
    paths["launcher_exe"] = str(root / "Launcher" / "PDLauncher.exe")
    paths["launcher_shortcut"] = str(root / "钢岚.lnk")
    config_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def main(argv: list[str]) -> int:
    exe_arg = " ".join(argv[1:]).strip().strip('"')
    if exe_arg:
        try:
            payload = update_config(Path(exe_arg))
        except Exception as exc:  # noqa: BLE001 - command-line diagnostic
            print(f"设置失败: {exc}")
            return 1
        print("已设置游戏路径:")
        print(f"  根目录: {payload['paths']['root']}")
        print(f"  客户端: {payload['paths']['client_exe']}")
        return 0

    import tkinter as tk
    from tkinter import filedialog, messagebox

    root_ui = tk.Tk()
    root_ui.withdraw()
    try:
        try:
            current = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            current_exe = Path(str(current.get("paths", {}).get("client_exe", "")))
            initial = current_exe.parent if current_exe.parent.is_dir() else None
        except Exception:  # noqa: BLE001 - show the picker even if config is unreadable
            initial = None
        if initial is None:
            for candidate in (
                Path(r"D:\Mecharashi\client"),
                Path(r"C:\Mecharashi\client"),
            ):
                if candidate.is_dir():
                    initial = candidate
                    break
        dialog_options: dict[str, object] = {
            "title": "选择钢岚客户端 Mecharashi.exe",
            "filetypes": [
                ("Mecharashi 客户端", "Mecharashi.exe"),
                ("可执行文件", "*.exe"),
                ("所有文件", "*.*"),
            ],
        }
        if initial is not None:
            dialog_options["initialdir"] = str(initial)
        selected = filedialog.askopenfilename(**dialog_options)
        if not selected:
            return 1
        try:
            payload = update_config(Path(selected))
        except Exception as exc:  # noqa: BLE001 - GUI diagnostic
            messagebox.showerror("设置游戏路径失败", str(exc))
            return 1
        messagebox.showinfo(
            "设置成功",
            "已更新 config.json。\n\n"
            f"根目录：{payload['paths']['root']}\n"
            f"客户端：{payload['paths']['client_exe']}\n\n"
            "现在可以双击“启动调度台.bat”。",
        )
        return 0
    finally:
        try:
            root_ui.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
