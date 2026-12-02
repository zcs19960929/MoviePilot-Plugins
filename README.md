# MoviePilot-Plugins

本仓库提供网盘订阅助手（CloudSubscribe），适用于 MoviePilot V3（3.0.0 及以上）。插件整合网盘与多渠道资源搜索，自动补充订阅缺失的影视内容。

## 安装

在 MoviePilot 插件市场添加以下仓库，搜索「网盘订阅助手」并安装。

```text
https://github.com/zcs19960929/MoviePilot-Plugins
```

从上游版本迁移时，先卸载上游插件并移除对应的插件市场源，避免相同的插件 ID 导致同名条目互相覆盖。

## 近期更新（3.3.9 - 3.3.12）

- 修复插件全页组件加载失败、配置页初始加载 404、云盘配置页空白等问题
- 新增 STRM 维护面板：按网盘目录预检/重建 STRM、修复旧播放链接、补齐 NFO
- 新增历史「重评/强评」、媒体页「补齐图片」、概览页「立即自动订阅」入口
- 分流策略（落盘模式 / STRM / NFO 白名单）开放为配置项，保存后立即生效

详见[插件源码与发布说明](plugins.v3/cloudsubscribe/README.md)中的「近期改动」章节。

- [插件源码与发布说明](plugins.v3/cloudsubscribe/README.md)
- [版本与更新记录](package.v3.json)
