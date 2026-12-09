"""数据目录 / 配置路径解析。

数据目录的查找顺序（优先级从高到低）：
1. 命令行 ``--data-dir`` 参数
2. 环境变量 ``LIFENOTES_DATA_DIR``
3. 便携模式：exe 同级目录存在 ``portable.txt`` 或 ``LifeNotesData`` 目录
4. 配置文件（默认 ``%APPDATA%\\LifeNotes\\config.json``）中的 ``data_dir``
5. 默认目录 ``我的文档\\LifeNotes``

程序不依赖系统临时目录也能启动：
``prepare_temp_dir()`` 会在 TEMP/TMP 不可写时，把 ``tempfile.tempdir`` 指向
数据目录 / 程序目录下的可写位置；配置目录也会依次尝试 AppData、用户目录、
数据目录、程序目录，最后才使用安全的临时目录。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

APP_NAME = "LifeNotes"
APP_CN_NAME = "生活笔记"
DB_FILENAME = "lifenotes.db"
PORTABLE_MARKER = "portable.txt"
PORTABLE_DATA_DIRNAME = "LifeNotesData"

_config_dir_cache: str | None = None
_temp_dir_cache: str | None = None
_data_dir_hint: str | None = None


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> str:
    """程序所在目录（打包后是 exe 所在目录）。"""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(relative: str) -> str:
    """读取随程序打包的资源（PyInstaller 解包目录或源码目录）。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidate = os.path.join(base, relative)
        if os.path.exists(candidate):
            return candidate
    return os.path.join(app_dir(), relative)


def is_writable_dir(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".lifenotes_write_test")
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def set_data_dir_hint(path: str | None) -> None:
    """告诉 paths 最终数据目录，配置/临时目录都不可写时可在数据目录里落地。"""
    global _data_dir_hint
    if not path:
        _data_dir_hint = None
        return
    try:
        _data_dir_hint = os.path.abspath(os.path.expanduser(path))
    except (OSError, ValueError):
        _data_dir_hint = None


def _candidate_temp_dirs() -> list[str]:
    """按可靠性排序的临时目录候选（去重，不依赖 tempfile.gettempdir）。"""
    candidates: list[str] = []
    env = os.environ.get("LIFENOTES_TEMP_DIR")
    if env:
        candidates.append(os.path.abspath(os.path.expanduser(env)))
    for name in ("TEMP", "TMP", "TMPDIR"):
        value = os.environ.get(name)
        if value:
            candidates.append(os.path.abspath(os.path.expanduser(value)))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, APP_NAME, "tmp"))
        candidates.append(os.path.join(local, "Temp"))
    roaming = os.environ.get("APPDATA")
    if roaming:
        candidates.append(os.path.join(roaming, APP_NAME, "tmp"))
    home = os.path.expanduser("~")
    if home and home != "~":
        candidates.append(os.path.join(home, f".{APP_NAME.lower()}", "tmp"))
    if _data_dir_hint:
        candidates.append(os.path.join(_data_dir_hint, "tmp"))
    candidates.append(os.path.join(app_dir(), ".lifenotes_tmp"))
    try:
        candidates.append(os.path.join(os.getcwd(), ".lifenotes_tmp"))
    except OSError:  # pragma: no cover
        pass
    # 去重，保持顺序
    seen: set[str] = set()
    result: list[str] = []
    for candidate in candidates:
        key = os.path.normcase(os.path.abspath(candidate))
        if key not in seen:
            seen.add(key)
            result.append(candidate)
    return result


def prepare_temp_dir() -> str | None:
    """确保 tempfile 有一个可写目录；成功返回目录，失败返回 None。

    必须在任何 ``tempfile.mkdtemp()`` 之前调用（main.py 启动时就会调用）。
    系统 TEMP/TMP 被策略/权限挡住时，自动退到数据目录、AppData 或程序目录下的 tmp。
    """
    global _temp_dir_cache
    if _temp_dir_cache:
        return _temp_dir_cache
    if tempfile.tempdir and is_writable_dir(tempfile.tempdir):
        _temp_dir_cache = tempfile.tempdir
        return _temp_dir_cache
    for candidate in _candidate_temp_dirs():
        if is_writable_dir(candidate):
            tempfile.tempdir = candidate
            _temp_dir_cache = candidate
            return candidate
    # 最后再试一次 Python 自己的默认逻辑；它可能仍会抛出 Errno 2
    try:
        fallback = tempfile.gettempdir()
    except OSError:
        return None
    if is_writable_dir(fallback):
        _temp_dir_cache = fallback
        return fallback
    return None


def _safe_temp_dir() -> str | None:
    return prepare_temp_dir()


def _candidate_config_dirs() -> list[str]:
    candidates: list[str] = []
    env = os.environ.get("LIFENOTES_CONFIG_DIR")
    if env:
        candidates.append(os.path.abspath(os.path.expanduser(env)))
    roaming = os.environ.get("APPDATA")
    if roaming:
        candidates.append(os.path.join(roaming, APP_NAME))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(os.path.join(local, APP_NAME))
    home = os.path.expanduser("~")
    if home and home != "~":
        candidates.append(os.path.join(home, f".{APP_NAME.lower()}"))
    candidates.append(os.path.join(app_dir(), ".lifenotes_config"))
    if _data_dir_hint:
        candidates.append(os.path.join(_data_dir_hint, ".lifenotes_config"))
    safe_temp = _safe_temp_dir()
    if safe_temp:
        candidates.append(os.path.join(safe_temp, APP_NAME))
    return candidates


def config_dir() -> str:
    global _config_dir_cache
    if _config_dir_cache:
        return _config_dir_cache
    for candidate in _candidate_config_dirs():
        if is_writable_dir(candidate):
            _config_dir_cache = candidate
            return candidate
    # 全部不可写时也不要调用会抛错的 tempfile.gettempdir()；
    # 数据目录 / 程序目录哪怕只读，也先返回一个路径，让 QSettings 自己静默失败。
    _config_dir_cache = _safe_temp_dir() or _data_dir_hint or app_dir() or os.getcwd()
    return _config_dir_cache


def config_file() -> str:
    return os.path.join(config_dir(), "config.json")


def load_config() -> dict:
    try:
        with open(config_file(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(config: dict) -> None:
    try:
        with open(config_file(), "w", encoding="utf-8") as fh:
            json.dump(config, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass


def default_data_dir() -> str:
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    home = os.path.expanduser("~")
    candidates = []
    if os.path.isdir(docs):
        candidates.append(os.path.join(docs, APP_NAME))
    candidates.append(os.path.join(home, APP_NAME))
    candidates.append(os.path.join(app_dir(), PORTABLE_DATA_DIRNAME))
    safe_temp = _safe_temp_dir()
    if safe_temp:
        candidates.append(os.path.join(safe_temp, APP_NAME))
    for candidate in candidates:
        if is_writable_dir(candidate):
            return candidate
    return candidates[0] if candidates else app_dir()


def portable_data_dir() -> str | None:
    base = app_dir()
    if os.path.exists(os.path.join(base, PORTABLE_MARKER)):
        return os.path.join(base, PORTABLE_DATA_DIRNAME)
    candidate = os.path.join(base, PORTABLE_DATA_DIRNAME)
    if os.path.isdir(candidate):
        return candidate
    return None


def resolve_data_dir(cli_arg: str | None = None) -> str:
    if cli_arg:
        return os.path.abspath(os.path.expanduser(cli_arg))
    env = os.environ.get("LIFENOTES_DATA_DIR")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    portable = portable_data_dir()
    if portable:
        return portable
    configured = load_config().get("data_dir")
    if configured:
        return os.path.abspath(os.path.expanduser(configured))
    return default_data_dir()


def set_data_dir(path: str) -> None:
    cfg = load_config()
    cfg["data_dir"] = os.path.abspath(path)
    save_config(cfg)


def db_path(data_dir: str) -> str:
    return os.path.join(data_dir, DB_FILENAME)


def settings_file() -> str:
    return os.path.join(config_dir(), "settings.ini")


def launch_command() -> tuple[str, list[str]]:
    """重启程序所需的命令。"""
    if is_frozen():
        return sys.executable, []
    script = os.path.join(app_dir(), "main.py")
    return sys.executable, [script]
