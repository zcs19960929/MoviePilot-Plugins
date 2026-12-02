# CloudSubscribe 源码目录

本目录包含 `CloudSubscribe` 的 MoviePilot V3 后端源码和前端构建产物。[安装方式](../../README.md#安装)见仓库首页。

## 目录职责

```text
cloudsubscribe/
├── __init__.py          # 插件入口、元数据及生命周期代理
├── requirements.txt     # Python 运行依赖
├── core/                # 领域模型、配置、平台适配和通用服务
├── drive/               # 网盘能力接口及提供方实现
├── handlers/            # 搜索、订阅、同步、通知和 API 编排
├── search/              # 搜索源客户端
├── utils/               # 文件解析、匹配、Magnet 和 STRM 工具
└── dist/assets/         # 随 Release ZIP 发布的 Vue 模块联邦构建产物
```

## 模块边界

- `core/` 定义插件自身业务模型与服务，不放具体网盘或搜索源实现。
- `drive/` 通过稳定能力协议接入网盘；调用方先检查能力，再获取对应服务。
- `search/` 只负责获取和标准化资源候选，不执行转存或文件处理。
- `handlers/` 组合领域服务并对接事件、API、通知和任务入口。
- `utils/` 仅保留无状态或低状态的通用辅助逻辑。

## 前端与发布

[`release-cloudsubscribe.yml`](../../.github/workflows/release-cloudsubscribe.yml) 将插件源码和 `dist/assets/` 中的前端构建产物一起打包发布。

插件版本必须同时更新：

- `__init__.py` 中的 `plugin_version`
- 仓库根目录 [`package.v3.json`](../../package.v3.json) 中的 `version`
- `package.v3.json` 中对应版本的 `history`

发布标签与资产命名遵循 MoviePilot 约定：

```text
CloudSubscribe_v<version>
cloudsubscribe_v<version>.zip
```

## 双网盘订阅与夸克入库

内置 Trakt 同步使用原有插件数据目录中的 Trakt 授权，每 15 分钟向 MoviePilot 添加待看订阅。115 与夸克的分享分别转存并整理到各自配置的目录。115 由 Drivemby 读取，夸克的 STRM 使用本插件播放代理的 `/q/<file_id>`。

在 MoviePilot 的配置页启用 STRM、NFO 和播放代理，填写 Jellyfin 可访问的代理地址，并将 MoviePilot 的本地媒体目录映射为 Jellyfin 中同一目录。对已经转存的夸克目录，先调用 `/strm/scan`，再调用 `/strm/rebuild`。两者均接收 `{"drive_key":"quark","cloud_path":"/已确认的夸克媒体目录","overwrite":"stale"}`。旧的 115 STRM 保留原文件。
