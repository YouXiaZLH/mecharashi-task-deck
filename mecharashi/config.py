"""Configuration loading and path resolution."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .vision import Template, load_template


@dataclass
class Config:
    data: dict[str, Any]
    path: Path

    @property
    def directory(self) -> Path:
        return self.path.parent

    def section(self, name: str) -> dict[str, Any]:
        value = self.data.get(name, {})
        if not isinstance(value, dict):
            raise ValueError(f"配置节 {name!r} 必须是对象")
        return value

    def resolve_path(self, value: str | Path) -> Path:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = self.directory / path
        return path.resolve()

    def template_dir(self) -> Path:
        automation = self.section("automation")
        directory = automation.get("template_dir", "templates")
        return self.resolve_path(directory)

    def load_templates(self) -> dict[str, Template]:
        elements = self.section("elements")
        templates: dict[str, Template] = {}
        for name, element in elements.items():
            if not isinstance(element, dict):
                raise ValueError(f"elements.{name} 必须是对象")
            filename = element.get("template")
            if not filename:
                raise ValueError(f"elements.{name}.template 未配置")
            templates[name] = load_template(self.template_dir() / filename, name=name)
        return templates

    def threshold(self, name: str) -> float:
        element = self.section("elements").get(name)
        if not isinstance(element, dict):
            raise KeyError(f"未配置元素 {name}")
        return float(element.get("threshold", 0.8))


def load_config(path: str | Path) -> Config:
    config_path = Path(path).expanduser().resolve()
    with config_path.open("r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("配置文件顶层必须是 JSON 对象")
    return Config(data=data, path=config_path)
