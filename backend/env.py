"""轻量级 .env 加载器（零第三方依赖，兼容 UTF-8 BOM 与 Windows 换行）。"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"


def _strip_inline_comment(value: str) -> str:
    """移除未加引号值尾部的行内注释（如 `foo # comment`），保留值内的 `#`（如 URL 片段）。"""
    for idx, ch in enumerate(value):
        if ch == "#" and idx > 0 and value[idx - 1].isspace():
            return value[:idx].rstrip()
    return value


def _parse_env_value(raw: str) -> str:
    value = raw.strip()
    if not value:
        return ""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return _strip_inline_comment(value)


def load_env_file(
    env_path: Path | None = None,
    *,
    override: bool = False,
) -> dict[str, str]:
    """从指定 `.env` 文件读取环境变量并写入 `os.environ`。

    默认 `override=False`，即命令行/系统已显式设置的环境变量优先级高于 `.env`。
    返回实际写入 `os.environ` 的键值对。
    """
    path = env_path or DEFAULT_ENV_PATH
    if not path.is_file():
        return {}

    loaded: dict[str, str] = {}
    text = path.read_text(encoding="utf-8-sig")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export ") and len(line) > 7:
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        value = _parse_env_value(raw_value)
        if override or key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded
