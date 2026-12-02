"""本机部署策略：转存目标网盘与派生文件开关。

策略值支持两级来源：优先读插件配置（transfer_target_mode / strm_drives /
scrape_drives，由配置页下发），未配置时回落到本模块的代码默认值。
插件在初始化与保存配置时调用 :func:`set_policy_config` 注入运行时配置。

策略语义：
- ``transfer_target_mode = "source"``：分享类资源一律转存到「分享所属网盘」，
  ``cloud_drive`` 退化为「主网盘 / 离线（ed2k、磁力）落盘盘」。
- ``transfer_target_mode = "fixed"``：保持上游行为，全部转存到 ``cloud_drive``。
- ``strm_drives`` / ``scrape_drives``：仅这些网盘生成 .strm 与 NFO/图片。
  115 由 Drivemby 直接挂载，不需要本地派生文件；夸克无法挂载，必须生成本地 STRM。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

# 运行时策略配置（由插件初始化/保存配置时注入；键缺失时回落以下默认值）
_policy_config: Dict[str, Any] = {}

DEFAULT_TARGET_MODE = "source"
DEFAULT_STRM_DRIVES = frozenset({"quark"})
DEFAULT_SCRAPE_DRIVES = frozenset({"quark"})

# 播放代理短链的路由段：d 保留给 115（兼容历史 STRM），q 给夸克
STRM_ROUTES: Dict[str, str] = {"115": "d", "quark": "q"}

# 各网盘的 STRM 模板；115 用 pickcode，夸克只能用 file_id
STRM_TEMPLATES: Dict[str, str] = {
    "115": "{base_url}/d/{pickcode}?/{file_name}",
    "quark": "{base_url}/q/{file_id}?/{file_name}",
}


def set_policy_config(config: Optional[Dict[str, Any]]) -> None:
    """注入插件配置，供策略函数在运行时读取。"""
    global _policy_config
    _policy_config = dict(config or {})


def normalize(value: Any) -> str:
    """规范化网盘标识。"""
    return str(value or "").strip().lower()


def _policy_value(key: str, default: Any) -> Any:
    value = _policy_config.get(key)
    if value is None or value == "":
        return default
    return value


def _policy_drives(key: str, default: frozenset) -> frozenset:
    raw = _policy_config.get(key)
    if raw is None or raw == "":
        return default
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple, set, frozenset)):
        return default
    values = frozenset(normalize(v) for v in raw if normalize(v))
    return values or default


def get_target_mode() -> str:
    """当前落盘模式（source / fixed）。"""
    mode = normalize(_policy_value("transfer_target_mode", DEFAULT_TARGET_MODE))
    return mode if mode in ("source", "fixed") else DEFAULT_TARGET_MODE


def get_strm_drives() -> frozenset:
    """应生成 .strm 的网盘集合。"""
    return _policy_drives("strm_drives", DEFAULT_STRM_DRIVES)


def get_scrape_drives() -> frozenset:
    """应生成 NFO/图片 的网盘集合。"""
    return _policy_drives("scrape_drives", DEFAULT_SCRAPE_DRIVES)


def follow_source() -> bool:
    """是否启用「跟随分享所属网盘」模式。"""
    return get_target_mode() == "source"


def resolve_target_key(
        source_key: Any = "",
        active_key: Any = "",
        explicit_target: Any = "",
        explicit_cross: bool = False,
) -> str:
    """解析本次转存的目标网盘。

    显式指定目标（手动资源带 target_cloud）优先；其次跟随分享源；
    离线资源没有分享源，回落到主网盘。
    """
    active = normalize(active_key)
    explicit = normalize(explicit_target)
    if explicit and (explicit_cross or explicit != active):
        return explicit
    if not follow_source():
        return active
    source = normalize(source_key)
    return source or active


def strm_enabled(drive_key: Any, master_enabled: bool) -> bool:
    """该网盘是否应生成 .strm。"""
    if not master_enabled:
        return False
    if not follow_source():
        return True
    return normalize(drive_key) in get_strm_drives()


def scrape_enabled(
        drive_key: Any,
        nfo_enabled: bool,
        image_enabled: bool,
) -> bool:
    """该网盘是否应生成 NFO/图片。"""
    if not (nfo_enabled or image_enabled):
        return False
    if not follow_source():
        return True
    return normalize(drive_key) in get_scrape_drives()


def strm_template(drive_key: Any, configured: Any = "") -> str:
    """该网盘使用的 STRM 模板：策略表优先，未命中回落全局配置。"""
    key = normalize(drive_key)
    if follow_source() and key in STRM_TEMPLATES:
        return STRM_TEMPLATES[key]
    return str(configured or "").strip()


def strm_route(drive_key: Any, configured: Any = "") -> str:
    """该网盘使用的代理路由段。"""
    key = normalize(drive_key)
    if follow_source() and key in STRM_ROUTES:
        return STRM_ROUTES[key]
    return str(configured or "").strip()


def drive_for_route(route: Any, default_key: Any = "") -> str:
    """代理路由段反查网盘标识；未命中回落默认网盘。"""
    segment = str(route or "").strip().strip("/")
    if follow_source():
        for key, value in STRM_ROUTES.items():
            if value == segment:
                return key
    return normalize(default_key)


def strm_drive_keys(active_key: Any = "") -> tuple:
    """需要构建 STRM 生成器的网盘集合。"""
    if not follow_source():
        return (normalize(active_key),)
    return tuple(sorted(get_strm_drives()))
