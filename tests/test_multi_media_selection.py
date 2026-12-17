import importlib.util
import logging
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch


def _stub_module(name: str, **attrs) -> ModuleType:
    mod = ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    return mod


def _load_modules():
    root = Path(__file__).resolve().parents[1] / "plugins.v3" / "cloudsubscribe"

    class OwnerDelegator:
        def __init__(self, owner):
            self._owner = owner

        def __getattr__(self, name):
            return getattr(self._owner, name)

    class _FakeMediaType:
        MOVIE = SimpleNamespace(value="电影")
        TV = SimpleNamespace(value="电视剧")

    class _FakeNotificationType:
        Plugin = "Plugin"

    class _FakeSubscribeOper:
        def get(self, _id):
            return None

        def list(self, *_args, **_kwargs):
            return []

    stubs = {
        "pytz": _stub_module("pytz"),
        "torf": _stub_module("torf", Torrent=object, TorfError=Exception),
        "app": _stub_module("app"),
        "app.core": _stub_module("app.core"),
        "app.core.config": _stub_module("app.core.config", settings=SimpleNamespace()),
        "app.core.event": _stub_module("app.core.event", Event=object),
        "app.core.metainfo": _stub_module("app.core.metainfo", MetaInfo=lambda v: v),
        "app.db": _stub_module("app.db", SessionFactory=object),
        "app.db.models": _stub_module("app.db.models"),
        "app.db.models.subscribe": _stub_module("app.db.models.subscribe", Subscribe=object),
        "app.db.subscribe_oper": _stub_module("app.db.subscribe_oper", SubscribeOper=_FakeSubscribeOper),
        "app.log": _stub_module("app.log", logger=logging.getLogger(__name__)),
        "app.schemas": _stub_module("app.schemas", Notification=dict),
        "app.schemas.event": _stub_module("app.schemas.event", ResourceDownloadEventData=object),
        "app.schemas.types": _stub_module(
            "app.schemas.types",
            MediaType=_FakeMediaType,
            NotificationType=_FakeNotificationType,
        ),
        "app.utils": _stub_module("app.utils"),
        "app.utils.string": _stub_module("app.utils.string", StringUtils=object),
        "cloudsubscribe": _stub_module("cloudsubscribe"),
        "cloudsubscribe.core": _stub_module(
            "cloudsubscribe.core",
            CloudDriveCapability=object,
            OwnerDelegator=OwnerDelegator,
        ),
        "cloudsubscribe.core.media": _stub_module(
            "cloudsubscribe.core.media",
            get_subscribe_by_media=lambda *a, **kw: None,
            legacy_media_ids=lambda *a, **kw: {},
            list_subscribes_by_tmdb_id=lambda *a, **kw: [],
            media_identity=lambda *a, **kw: None,
            media_server_tmdb_filters=lambda *a, **kw: {},
            tmdb_id_of=lambda obj: getattr(obj, "tmdbid", 0),
        ),
        "cloudsubscribe.core.services": _stub_module("cloudsubscribe.core.services"),
        "cloudsubscribe.core.hook": _stub_module("cloudsubscribe.core.hook"),
        "cloudsubscribe.search": _stub_module("cloudsubscribe.search"),
        "cloudsubscribe.search.matching": _stub_module(
            "cloudsubscribe.search.matching",
            missing_episode_coverage=lambda *a, **kw: {},
        ),
        "cloudsubscribe.search.types": _stub_module(
            "cloudsubscribe.search.types",
            PREVIEW_PROVIDER_KEYS=("115",),
            resource_type_from_url=lambda _url: "115",
            resource_type_name=lambda _kind, default="": "115网盘" if _kind == "115" else default,
        ),
        "cloudsubscribe.utils": _stub_module("cloudsubscribe.utils"),
        "cloudsubscribe.utils.cache": _stub_module(
            "cloudsubscribe.utils.cache",
            create_platform_ttl_cache=lambda *_a, **_kw: {},
        ),
        "cloudsubscribe.utils.episodes": _stub_module(
            "cloudsubscribe.utils.episodes",
            format_episode_ranges=lambda *a, **kw: "",
            season_total_episodes=lambda *a, **kw: 0,
        ),
    }

    with patch.dict(sys.modules, stubs):
        platform_spec = importlib.util.spec_from_file_location(
            "cloudsubscribe.core.services.platform",
            root / "core" / "services" / "platform.py",
        )
        platform_mod = importlib.util.module_from_spec(platform_spec)
        platform_spec.loader.exec_module(platform_mod)

        events_spec = importlib.util.spec_from_file_location(
            "cloudsubscribe.core.hook.events",
            root / "core" / "hook" / "events.py",
        )
        events_mod = importlib.util.module_from_spec(events_spec)
        events_spec.loader.exec_module(events_mod)

    return platform_mod, events_mod


platform_mod, events_mod = _load_modules()


class _FakeOwner:
    pass


class MultiMediaSelectionTest(unittest.TestCase):
    def _build_service(self):
        owner = _FakeOwner()
        service = platform_mod.PlatformIntegrationService(owner)
        service._link_selection_cache = {}
        service._sync_handler = None
        synced = []

        def fake_preview(_links):
            return [
                {"title": "第一序列", "media_type": "tv", "seasons": [2]},
                {"title": "雪中悍刀行", "media_type": "tv", "seasons": [1]},
            ]

        def fake_search(payload):
            title = payload.get("title")
            if title == "第一序列":
                return {
                    "success": True,
                    "data": {
                        "items": [{
                            "tmdb_id": 230001,
                            "media_type": "tv",
                            "media_type_name": "电视剧",
                            "title": "第一序列",
                            "year": "2023",
                        }],
                    },
                }
            if title == "雪中悍刀行":
                return {
                    "success": True,
                    "data": {
                        "items": [
                            {
                                "tmdb_id": 89614,
                                "media_type": "tv",
                                "media_type_name": "电视剧",
                                "title": "雪中悍刀行",
                                "year": "2021",
                            },
                            {
                                "tmdb_id": 288888,
                                "media_type": "tv",
                                "media_type_name": "电视剧",
                                "title": "雪中悍刀行",
                                "year": "2026",
                            },
                        ],
                    },
                }
            return {"success": True, "data": {"items": []}}

        def fake_manual_sync(payload, wait=False):
            synced.append(payload)
            media = dict(payload.get("media") or {})
            if media.get("tmdb_id") == 230001:
                media.setdefault("title", "第一序列")
                media.setdefault("year", "2023")
            elif media.get("tmdb_id") == 288888:
                media.setdefault("title", "雪中悍刀行")
                media.setdefault("year", "2026")
            return {"success": True, "message": "已转存 1 个文件", "data": {"media": media}}

        service._preview_link_media_candidates = fake_preview
        service.api_vue_search_tmdb_candidates = fake_search
        service.api_vue_start_manual_sync = fake_manual_sync
        return service, synced

    def test_multi_media_returns_pending_selection_and_resumes_on_choice(self):
        service, synced = self._build_service()
        link = "https://115cdn.com/s/swlbby33w30?password=q784#"
        scope = "telegram:Telegram:tg:1001"

        result = service.submit_platform_links(
            resource_links=link,
            wait=True,
            selection_scope=scope,
        )

        # 第一序列 unique -> synced immediately; 雪中悍刀行 ambiguous -> pending selection
        self.assertEqual(len(synced), 1)
        self.assertEqual(synced[0]["media"]["tmdb_id"], 230001)
        pending = result["data"].get("pending_selections") or []
        self.assertEqual(len(pending), 1)
        selection_id = pending[0]["data"]["selection_id"]
        self.assertTrue(selection_id)
        self.assertIn(selection_id, service._link_selection_cache)

        # User clicks the 2026 animation candidate button
        follow_up = service.submit_platform_links(
            selection_id=selection_id,
            media_type="tv",
            tmdb_id=288888,
            wait=True,
            selection_scope=scope,
        )
        self.assertTrue(follow_up["success"])
        self.assertEqual(len(synced), 2)
        self.assertEqual(synced[1]["media"]["tmdb_id"], 288888)
        self.assertEqual(synced[1]["media"]["seasons"], [1])
        self.assertNotIn(selection_id, service._link_selection_cache)

    def test_telegram_handler_posts_selection_buttons_and_keeps_summary_aligned(self):
        service, _ = self._build_service()
        class CloudSubscribe:
            pass

        owner = CloudSubscribe()
        owner.submit_platform_links = service.submit_platform_links
        owner.extract_resource_links = service.extract_resource_links
        handler = events_mod.PluginEventHandler(owner)

        edited = []
        posted = []
        handler._edit_progress_message = lambda event_data, title, text, buttons=None: (
            edited.append((title, text, buttons)) or True
        )
        handler._post_command_message = lambda event_data, title, text, buttons=None: (
            posted.append((title, text, buttons))
        )

        handler._submit_remote_links(
            event_data={
                "channel": "Telegram",
                "source": "tg",
                "userid": "1001",
                "progress_message": {"message_id": 1, "chat_id": 2},
            },
            raw_links="https://115cdn.com/s/swlbby33w30?password=q784#",
        )

        self.assertEqual(len(edited), 1)
        summary_text = edited[0][1]
        self.assertIn("1. 第一序列 (2023) · 电视剧 · S02", summary_text)
        self.assertIn("已转存 1 个文件", summary_text)
        self.assertIn("2. “雪中悍刀行”匹配到多个 TMDB 媒体，请先选择", summary_text)
        self.assertIn("请在下方消息中点选正确候选", summary_text)

        self.assertEqual(len(posted), 1)
        sel_title, sel_text, sel_buttons = posted[0]
        self.assertIn("请选择媒体", sel_title)
        self.assertIn("雪中悍刀行 (2021)", sel_text)
        self.assertIn("雪中悍刀行 (2026)", sel_text)
        self.assertEqual(len(sel_buttons), 2)
        self.assertTrue(sel_buttons[0][0]["callback_data"].startswith("[PLUGIN]CloudSubscribe|cl|"))
        self.assertTrue(sel_buttons[1][0]["callback_data"].endswith("|t|288888"))


if __name__ == "__main__":
    unittest.main()
