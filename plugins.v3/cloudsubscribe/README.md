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

## 近期改动（3.3.9 - 3.3.12）

### 修复

- **插件全页组件加载失败**（3.3.9）：前端模块联邦 shared 配置的 `generate:false` 使 vuetify 被解析成构建机的 `/node_modules/.vite/deps` 预构建路径，部署后 404，宿主 `get("./AppPage")` 失败并报「无法加载插件全页组件」。现改为生成 `__federation_shared_vue/vuetify` chunk，由 `importShared` 消费宿主依赖，与官方插件构建方式对齐。
- **配置页初始加载 404**（3.3.12）：新增 `GET /config/load` 路由返回插件当前完整配置，Vue 配置页首次读取不再失败（321 个配置键正常下发）。
- **云盘配置页空白**：`DriverRegistry` 的类级缓存曾在早期加载失败后固化，`driver_schemas` 恒为空。进程重启后恢复；`ui_options?scope=drive` 现可正常下发全部网盘的转存/媒体路径表单。
- **资源类型选不到夸克**（3.3.8）：`cloud_drives` 现下发 `resource_types` 与 `capabilities`，「跟随分享网盘」模式下把各已启用网盘的分享类型并入主盘候选。

### 新增 UI

- **STRM 维护面板**（3.3.10/3.3.11）：插件主页面与仪表盘面板小部件双入口。选择目标网盘与网盘目录后，先「预检」统计缺失/空文件/过期/待写入数量，再「执行重建」按目录生成 STRM 并补齐 NFO，可修复历史遗留的 `/d/` 播放链接。对应 `POST /strm/scan` 与 `POST /strm/rebuild`，参数为 `drive_key`、`cloud_path`、`overwrite`（missing/stale/all）、`recursive`、`limit`。
- **历史工具栏「重评 / 强评」**：分别调用 `POST /batch_re_score`（对已有 STRM 的订阅批量评分写入 `episode_priority`，不修改文件）与 `POST /force_re_score`（清空评分缓存后按磁盘 STRM 重新评分，覆盖旧值），均带确认弹窗与加载态。
- **媒体页「补齐图片」**：对指定剧集目录分批补齐 TMDB 海报/背景图。「预演」只统计不写盘，「执行」才下载写入（`POST /media/refresh_images`，`dry_run` 默认开启）。
- **概览页「立即自动订阅」**：按当前榜单配置立即抓取一次，无需等待定时任务（`POST /auto_subscribe/run`）。
- **转存设置「本机分流策略」字段组**（3.3.12）：`transfer_target_mode`（跟随分享网盘/固定主网盘）、`strm_drives`、`scrape_drives` 三个键从代码常量改为运行时读插件配置，未配置时回落代码默认值，保存后立即生效，无需重启。核心逻辑见 `core/policy.py`。

### 前端构建与部署约定

- 模块联邦 shared 的 `generate` 必须开启；关闭会让 vuetify 落到构建机的 dev 预构建路径（`/node_modules/.vite/deps`），部署后必 404。
- 部署前端产物时**只增不删**：保留旧 hash chunk，避免浏览器缓存的旧 `remoteEntry.js` 请求已删除文件而 404。
- 每次前端变更必须升级 `plugin_version`：`plugin/remotes` 返回的 `?v=<version>` 是浏览器缓存键，版本不变则浏览器永远复用旧入口。
