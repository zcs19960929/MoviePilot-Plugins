"""本机部署策略：转存目标网盘与派生文件开关。

MoviePilot 的插件配置由前端表单驱动，未在表单声明的键在保存时会被丢弃，
因此本机特有的分流策略以代码常量表达，不进入 UIConfig。

策略语义：
- ``TRANSFER_TARGET_MODE = "source"``：分享类资源一律转存到「分享所属网盘」，
  ``cloud_drive`` 退化为「主网盘 / 离线（ed2k、磁力）落盘盘」。
- ``TRANSFER_TARGET_MODE = "fixed"``：保持上游行为，全部转存到 ``cloud_drive``。
- ``STRM_DRIVES`` / ``SCRAPE_DRIVES``：仅这些网盘生成 .strm 与 NFO/图片。
  115 由 Drivemby 直接挂载，不需要本地派生文件；夸克无法挂载，必须生成本地 STRM。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

TRANSFER_TARGET_MODE = "source"

STRM_DRIVES = frozenset({"quark"})
SCRAPE_DRIVES = frozenset({"quark"})

# 播放代理短链的路由段：d 保留给 115（兼容历史 STRM），q 给夸克
STRM_ROUTES: Dict[str, str] = {"115": "d", "quark": "q"}

# 各网盘的 STRM 模板；115 用 pickcode，夸克只能用 file_id
STRM_TEMPLATES: Dict[str, str] = {
    "115": "{base_url}/d/{pickcode}?/{file_name}",
    "quark": "{base_url}/q/{file_id}?/{file_name}",
}


def normalize(value: Any) -> str:
    """规范化网盘标识。"""
    return str(value or "").strip().lower()


def follow_source() -> bool:
    """是否启用「跟随分享所属网盘」模式。"""
    return normalize(TRANSFER_TARGET_MODE) == "source"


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
    return normalize(drive_key) in STRM_DRIVES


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
    return normalize(drive_key) in SCRAPE_DRIVES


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
    return tuple(sorted(STRM_DRIVES))
