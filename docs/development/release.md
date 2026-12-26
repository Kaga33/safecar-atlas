# 常规版本快照发布指南

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md) · [版本与快照](versions.md) · [高风险变更复核](approvals.md)

本页替代原 7.12–7.19 跨云检查点与离线双版本签发演练说明（对应零产出模拟代码 `workbench_server/version_release.py` 已于 P1-PR3 彻底移除）。当前主站仍保留 [VersionBrowser](../../src/components/VersionBrowser.tsx) 与 `src/data/versions.json` 静态加载器，正式版本发布默认保持关闭。

## 当前保护状态

- **静态加载与构建校验不变**：仓库无 `src/data/versions.json` 时，Vite 构建不调用 Python、不产出版本资源；存在该文件时，[vite.config.ts](../../vite.config.ts) 调用 [scripts/build_versions.py](../../scripts/build_versions.py) 复用 [scripts/version_catalog.py](../../scripts/version_catalog.py) 执行闭合结构、原车归属与来源白名单校验，并输出带 SHA-256 的静态 JSON 供前端只读加载。
- **门禁阻断不变**：[scripts/catalog_guard.py](../../scripts/catalog_guard.py) 持续执行 `VERSION_REMOVAL`、`VERSION_INVALID_CHANGE`、`VERSION_BINDING_CHANGED` 与 `VERSION_RELEASE_PENDING` 硬红线拦截；[.github/workflows/ci.yml](../../.github/workflows/ci.yml) 要求 `src/data/versions.json` 变更独占 PR（不与车型、图片、代码或文档混改）。

## 未来启用正式版本快照发布的常规流程

如需正式上线首份或后续 `src/data/versions.json`，不再建设跨云独立控制端或离线双版本私钥签发体系，统一沿用[方案 A 高风险复核机制](approvals.md)：

1. **获准解锁**：经负责人明确授权后，在独立代码 PR 中将 `VERSION_RELEASE_PENDING` 由硬红线调整为人工复核项（继续保留 `VERSION_REMOVAL`、`VERSION_INVALID_CHANGE`、`VERSION_BINDING_CHANGED` 为不可绕过的硬红线）。
2. **纯数据 PR 提交**：另建只包含 `src/data/versions.json` 的纯数据 PR；本地预先运行 `py -3 -B -X utf8 scripts/build_versions.py`、`scripts/catalog_guard.py compare origin/main`、`npm.cmd run build` 验证快照、前端 `VersionBrowser` 渲染与构建产物。
3. **站长复核与上线验收**：站长核对官方来源、原车归属与 GitHub Actions Job Summary 差异，确认没有未解决的 `changes_requested` 后，在最新提交上添加 `maintainer-approved-high-risk` 标签。无需自审 `APPROVED`，必需检查通过后手动合并。合并后核对主线 CI、EdgeOne 实际部署产物摘要、移动端微信首屏与旧缓存回退能力。
