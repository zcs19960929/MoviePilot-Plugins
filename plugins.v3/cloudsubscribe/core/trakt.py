"""Trakt 待看同步：设备码授权、Token 刷新、Watchlist → MoviePilot 订阅。

设计要点：
- 不新增 UI 配置项（本机策略下沉到代码/状态文件），避免前端表单保存时丢键；
- 状态文件默认落在插件数据目录 ``/config/plugins/CloudSubscribe/trakt.json``，
  由外部写入 client_id 与首次授权得到的 token；
- 新版 Trakt 把 OAuth 路由迁到 auth.trakt.tv，新建应用走 PKCE 且不签发
  client_secret，因此本模块不依赖 client_secret 与 oob redirect_uri；
- access_token 有效期 7 天，refresh_token 单次使用，刷新后必须整体替换；
- 仅依赖标准库 urllib，不引入新依赖。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from inspect import signature
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from app.log import logger

from .media import TMDB_SOURCE, coerce_media_source

DEVICE_CODE_URL = "https://auth.trakt.tv/oauth/device/code"
DEVICE_TOKEN_URL = "https://auth.trakt.tv/oauth/device/token"
REFRESH_TOKEN_URL = "https://auth.trakt.tv/oauth/token"
API_BASE = "https://api.trakt.tv"

_REQUEST_TIMEOUT = 30
_WATCHLIST_PAGE_SIZE = 250  # Trakt 分页接口允许的最大页大小
_TOKEN_SAFETY_SECONDS = 300
_DEFAULT_EXPIRES_IN = 604800  # 新版 access_token 有效期 7 天
_STATE_FILENAME = "trakt.json"
_STATE_PATH_CANDIDATES = (
    Path("/config/plugins/CloudSubscribe") / _STATE_FILENAME,
)


def resolve_state_path(data_path: Any = "") -> Path:
    """定位 Trakt 状态文件：优先插件数据目录，其次固定挂载路径。"""
    if data_path:
        try:
            candidate = Path(str(data_path)).expanduser() / _STATE_FILENAME
            candidate.parent.mkdir(parents=True, exist_ok=True)
            return candidate
        except Exception:  # noqa: BLE001 - 路径不可写时回退
            pass
    for candidate in _STATE_PATH_CANDIDATES:
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
        except Exception:  # noqa: BLE001
            continue
        target = candidate.parent / _STATE_FILENAME
        if target.parent.is_dir():
            return target
    return _STATE_PATH_CANDIDATES[0]


class TraktError(RuntimeError):
    """Trakt 接口调用失败。"""


class TraktClient:
    """最小可用的 Trakt 客户端：只管授权、刷新与 Watchlist 读取。"""

    def __init__(self, state_path: Optional[Path] = None):
        self.state_path = state_path or resolve_state_path()
        self._state: Dict[str, Any] = self._load()

    # ---------------- 状态 ----------------
    def _load(self) -> Dict[str, Any]:
        try:
            raw = self.state_path.read_text(encoding="utf-8")
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except Exception as error:  # noqa: BLE001
            logger.warning(f"读取 Trakt 状态失败：{error}")
            return {}

    def _save(self) -> None:
        try:
            self.state_path.write_text(
                json.dumps(self._state, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(f"保存 Trakt 状态失败：{error}")

    @property
    def client_id(self) -> str:
        return str(self._state.get("client_id") or "").strip()

    @property
    def client_secret(self) -> str:
        # 新版 PKCE 应用不签发 client_secret，保留字段仅为兼容旧状态文件。
        return str(self._state.get("client_secret") or "").strip()

    @property
    def access_token(self) -> str:
        return str(self._state.get("access_token") or "").strip()

    def configured(self) -> bool:
        return bool(self.client_id and self.access_token)

    # ---------------- HTTP ----------------
    @staticmethod
    def _request(
            method: str,
            url: str,
            payload: Optional[Dict[str, Any]] = None,
            headers: Optional[Dict[str, str]] = None,
            *,
            include_response_headers: bool = False,
    ) -> Any:
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        request.add_header("Accept", "application/json")
        request.add_header("User-Agent", "MoviePilot-CloudSubscribe/3.3.1")
        for key, value in (headers or {}).items():
            if value:
                request.add_header(key, value)
        try:
            with urllib.request.urlopen(request, timeout=_REQUEST_TIMEOUT) as response:
                body = response.read().decode("utf-8") or "{}"
                response_headers = response.headers if include_response_headers else None
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8") or "{}"
            raise TraktError(f"HTTP {error.code}: {body[:200]}") from error
        except Exception as error:  # noqa: BLE001
            raise TraktError(f"请求失败：{error}") from error
        try:
            result = json.loads(body)
        except json.JSONDecodeError:
            result = {}
        return (result, response_headers) if include_response_headers else result

    def _api_headers(self) -> Dict[str, str]:
        return {
            "trakt-api-version": "2",
            "trakt-api-key": self.client_id,
            "Authorization": f"Bearer {self.access_token}",
        }

    # ---------------- 授权 ----------------
    def request_device_code(self) -> Dict[str, Any]:
        """申请设备码；返回体含 user_code / verification_url / device_code。"""
        if not self.client_id:
            raise TraktError("未配置 client_id")
        payload = self._request("POST", DEVICE_CODE_URL, {"client_id": self.client_id})
        if not isinstance(payload, dict) or not payload.get("device_code"):
            raise TraktError(f"设备码响应异常：{payload}")
        self._state["pending_device"] = {
            "device_code": payload.get("device_code"),
            "user_code": payload.get("user_code"),
            "verification_url": payload.get("verification_url"),
            "expires_at": int(time.time()) + int(payload.get("expires_in") or 600),
            "interval": int(payload.get("interval") or 5),
        }
        self._save()
        return payload

    def poll_device_token(self, device_code: str) -> Optional[Dict[str, Any]]:
        """轮询设备码换取 token；等待中返回 None，成功后落盘。

        新版 auth.trakt.tv 在用户尚未授权时返回 HTTP 400 且响应体为空（{}），
        与旧版 authorization_pending JSON 错误等价，按「继续等待」处理。
        """
        payload = {
            "code": device_code,
            "client_id": self.client_id,
        }
        try:
            token = self._request("POST", DEVICE_TOKEN_URL, payload)
        except TraktError as error:
            text = str(error)
            lowered = text.lower()
            if "authorization_pending" in lowered or "slow_down" in lowered:
                return None
            if "http 400" in lowered and "{}" in text:
                return None
            raise
        if not isinstance(token, dict) or not token.get("access_token"):
            return None
        self._apply_token(token)
        return token

    def _apply_token(self, token: Dict[str, Any]) -> None:
        created_at = int(token.get("created_at") or time.time())
        expires_in = int(token.get("expires_in") or _DEFAULT_EXPIRES_IN)
        self._state.update({
            "access_token": token.get("access_token"),
            # refresh_token 单次使用，响应里没有时保留旧值，有则必须整体替换
            "refresh_token": token.get("refresh_token") or self._state.get("refresh_token"),
            "scope": token.get("scope"),
            "token_type": token.get("token_type") or "Bearer",
            "created_at": created_at,
            "expires_at": created_at + expires_in,
        })
        self._state.pop("pending_device", None)
        self._save()

    def ensure_token(self) -> bool:
        """确保持有可用 token；必要时刷新。"""
        if not self.client_id:
            return False
        expires_at = int(self._state.get("expires_at") or 0)
        if self.access_token and expires_at - _TOKEN_SAFETY_SECONDS > time.time():
            return True
        refresh_token = str(self._state.get("refresh_token") or "").strip()
        if not refresh_token:
            return bool(self.access_token)
        payload = {
            "refresh_token": refresh_token,
            "client_id": self.client_id,
            "grant_type": "refresh_token",
        }
        try:
            token = self._request("POST", REFRESH_TOKEN_URL, payload)
        except TraktError as error:
            logger.warning(f"Trakt token 刷新失败：{error}，可能需要重新授权")
            return bool(self.access_token)
        if isinstance(token, dict) and token.get("access_token"):
            self._apply_token(token)
            logger.info("Trakt token 已刷新")
            return True
        return bool(self.access_token)

    # ---------------- 数据 ----------------
    def watchlist(self, kind: str) -> List[Dict[str, Any]]:
        """按页读取 Watchlist；kind 取 shows / movies。"""
        rows: List[Dict[str, Any]] = []
        page = page_count = 1
        headers = self._api_headers()
        while page <= page_count:
            query = urllib.parse.urlencode({
                "extended": "full", "page": page, "limit": _WATCHLIST_PAGE_SIZE,
            })
            url = f"{API_BASE}/sync/watchlist/{kind}?{query}"
            try:
                payload, response_headers = self._request(
                    "GET", url, headers=headers, include_response_headers=True,
                )
            except TraktError as error:
                logger.warning(f"读取 Trakt Watchlist({kind}) page={page} 失败：{error}")
                break  # 保留前面已读到的条目
            if not isinstance(payload, list) or not payload:
                break
            rows.extend(payload)
            if page == 1:
                try:
                    page_count = int(response_headers.get("X-Pagination-Page-Count", "1"))
                except (TypeError, ValueError):
                    logger.warning(f"Trakt Watchlist({kind}) 页数无效，仅处理第一页")
            page += 1
        return rows


def _iter_entries(kind: str, rows: Iterable[Dict[str, Any]]) -> Iterable[Dict[str, Any]]:
    """把 Trakt Watchlist 行摊平成 {tmdb_id, title, year, kind}。"""
    singular = "show" if kind == "shows" else "movie"
    for row in rows or []:
        media = (row or {}).get(singular) or {}
        ids = (media.get("ids") or {})
        tmdb_id = ids.get("tmdb")
        if not tmdb_id:
            continue
        yield {
            "kind": kind,
            "tmdb_id": int(tmdb_id),
            "title": str(media.get("title") or "").strip(),
            "year": media.get("year"),
        }


def add_watchlist_subscription(chain: Any, kind: str, entry: Dict[str, Any]) -> bool:
    """以 Trakt 提供的 TMDB 身份创建订阅，复用已存在的订阅。"""
    from app.schemas.types import MediaType

    media_id = str(entry.get("tmdb_id") or "").strip()
    if not media_id.isdecimal() or int(media_id) <= 0:
        return False
    title = str(entry.get("title") or "").strip()
    if not title or kind not in {"shows", "movies"}:
        return False

    args = {
        "title": title,
        "year": str(entry.get("year") or ""),
        "mtype": MediaType.TV if kind == "shows" else MediaType.MOVIE,
        "season": None,
        "exist_ok": True,
        "message": False,
    }
    parameters = signature(chain.add).parameters
    if "tmdbid" in parameters and "media_source" not in parameters:
        args["tmdbid"] = int(media_id)
    else:
        args.update(media_source=coerce_media_source(TMDB_SOURCE), media_id=media_id)
    result = chain.add(**args)
    subscribe_id, message = result if isinstance(result, tuple) else (result, "")
    if subscribe_id:
        logger.info(f"Trakt 待看已关联订阅：{title}（订阅 ID {subscribe_id}）")
        return True
    logger.debug(f"Trakt 待看未关联订阅：{title}，{message}")
    return False


def run_watchlist_sync(
        subscribe: Callable[[str, Dict[str, Any]], Any],
        state_path: Optional[Path] = None,
        max_per_run: int = 10,
) -> Dict[str, int]:
    """拉取 Watchlist 并逐条交给订阅回调；返回统计。"""
    client = TraktClient(state_path)
    summary = {"shows": 0, "movies": 0, "added": 0, "skipped": 0, "failed": 0}
    if not client.configured():
        logger.debug("Trakt 未配置 client_id/access_token，跳过本次同步")
        return summary
    if not client.ensure_token():
        logger.warning("Trakt 未授权或 token 不可用，跳过本次同步")
        return summary

    seen = client._state.get("synced") or {}
    if not isinstance(seen, dict):
        seen = {}
    budget = max(1, int(max_per_run or 10))

    for kind in ("shows", "movies"):
        rows = list(_iter_entries(kind, client.watchlist(kind)))
        summary[kind] = len(rows)
        known = set(seen.get(kind) or [])
        for entry in rows:
            if summary["added"] >= budget:
                break
            key = str(entry["tmdb_id"])
            if key in known:
                summary["skipped"] += 1
                continue
            try:
                result = subscribe(kind, entry)
            except Exception as error:  # noqa: BLE001
                logger.warning(f"Trakt 订阅创建失败：{entry.get('title')} - {error}")
                summary["failed"] += 1
                continue
            if result:
                summary["added"] += 1
                known.add(key)
            else:
                summary["skipped"] += 1
        seen[kind] = sorted(known)

    client._state["synced"] = seen
    client._state["last_sync"] = int(time.time())
    client._save()
    if summary["added"]:
        logger.info(
            f"Trakt 待看同步完成：新增订阅 {summary['added']} 条"
            f"（剧集 {summary['shows']} / 电影 {summary['movies']} 在列）"
        )
    else:
        logger.debug(
            f"Trakt 待看同步完成：无新增（剧集 {summary['shows']} / 电影 {summary['movies']}）"
        )
    return summary
