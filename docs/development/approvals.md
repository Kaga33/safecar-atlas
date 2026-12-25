# 高风险变更复核与护栏规则

[开发指南](../../DEVELOPMENT.md) · [当前交接](../HANDOFF.md)

先读[保护与发布边界](protection.md)。任何正式车型数据变更均须保留原始依据、适用年款与市场范围，未知项保持未知。

## 7.5 高风险变更分级护栏与站长人工复核（方案 A）

自 P0-PR2 起，项目正式退役原有的离线 Ed25519 私钥签名、`CATALOG_APPROVAL_BUNDLE` 临时 Secret 轮换以及按单车/日期硬编码一次性审批范围的做法，改由 **`scripts/catalog_guard.py` 精确差异护栏 + GitHub Actions Job Summary 前后对照表 + 只读 `GITHUB_TOKEN` 最新提交打标绑定校验 + GitHub 原生 Branch Protection** 承担高风险复核。

> 过渡说明：为遵守旧版 CI 路径隔离规则，历史遗留的 `scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub` 在 P0-PR2 中保持不动，将于 P0-PR3 单独清理退役；若 GitHub 仓库仍残留旧的 `CATALOG_APPROVAL_BUNDLE` Secret，合入 P0-PR2 后即可由站长安全删除。

### 两级阻断边界

`scripts/catalog_guard.py compare` 继续执行全量结构化差异扫描，将所有阻断项明确分为两级（任何未列入人工复核白名单的未知阻断码一律按硬红线 fail-closed 处理）：

| 级别 | 触发阻断码 | 处理方式 |
| --- | --- | --- |
| **硬红线（`HARD_REDLINE_CODES`）** | `CAR_REMOVED_OR_RENAMED`、`IDENTITY`、`REPORT_REMOVED`、`REPORT_REASSIGNED`、`REPORT_URL_MISSING`、`UNRECOGNIZED_REPORT_URL`、`UNEXPLAINED_JSON_CHANGE`、`BULK_CLEAR`、`BULK_SAFETY`、`PROFILE_PROTECTED_CHANGE`、`VERSION_*` | **始终阻断 CI**。即使为 PR 添加复核标签或传 `--allow-manual-review` 也无法放行，必须排查误操作或回退异常改动。 |
| **人工复核项（`MANUAL_REVIEW_CODES`）** | `VERIFIED_FIELD`、`VERIFICATION`、`CAR_ADDED`（已核验新车）、`REPORT_CHANGED`、`REPORT_ADDED`（已核验/共享）、`REPORT_ORDER_OR_SET`、`PREFERRED_REPORT_CHANGED`、`SAFETY_FIELD_REMOVED`、`SAFETY_TYPE_CHANGED`、`LINK_REMOVED`、`EVIDENCE_REMOVED`、`IMAGE_REFERENCE`、`IMAGE_REMOVED`、`IMAGE_REPLACED` | **默认阻断 PR CI（`BLOCKED_REVIEW_REQUIRED`）**，并在 GitHub Actions Job Summary 中按「硬红线 → 人工复核 → 常规变更」优先渲染前后对照表（超出 80 行时按类别分别统计未展开项，长字段截断时给出提示与 `--json` 查看指引）。站长逐项核对原始依据与差异无误后，在当前最新提交上添加 **`maintainer-approved-high-risk`** 标签，无未解决的 `changes_requested` 时通过检查（`PASS_MANUAL_REVIEW`）。 |

### 标签与最新提交绑定校验（单站长仓库适配）

由单站长核对 Job Summary 和原始依据后在最新提交打标，无需自审 `APPROVED`。CI 使用只读 `GITHUB_TOKEN`（仅 `contents: read`、`issues: read`、`pull-requests: read`）核验放行条件。无法确认时继续阻断人工复核项。

1. **权限核验**：标签当前存在且最新一次 `labeled` 事件由具备仓库 `admin` 或 `maintain` 权限的账号触发（`triage`、普通 `write`、`read` 及外部贡献者均被拒绝；在受限 Fork PR 返回 HTTP 403 时仅允许个人仓库所有者账号本身兜底）。
2. **最新提交绑定**：
   - `pull_request` 的 `synchronize` 事件一律不采信原有标签并阻断放行；
   - 通过 PR 实时详情与时间线校验最新一次 `labeled` 发生在当前 `head.sha` 进入时间线之后，且打标之后不存在新的 `committed`、`head_ref_force_pushed`、`base_ref_changed`、`base_ref_force_pushed`、`reopened` 或该标签的 `unlabeled` 事件；
   - 若打标后又推送了新提交，CI 自动阻断并提示站长复核最新差异后**移除并重新添加** `maintainer-approved-high-risk` 标签。
3. **修改请求**　在 PR 上按时间顺序逐页检查全部审查记录。任何审查人仍有有效的 `changes_requested` 时，即使打标也不能放行。须由同一审查人重新批准，或按权限正式撤销该请求。评论、待提交的审查和他人的批准都不能替代处理。即使先打了标签，后续审查提交、编辑或撤销也会触发 `pull_request_review` 重新检查。

### 合并 P0-PR2 前必须核验的 GitHub 分支保护清单

因 `push` 到 `main` 的合并后事件仅用于已通过 PR 门禁的提交（仍保留全部硬红线拦截），**合并 P0-PR2 前站长必须在 GitHub 仓库设置中逐项核验 `main` 分支保护规则（Branch Protection / Ruleset）**：

- [ ] 已创建仓库标签 `maintainer-approved-high-risk`，确认站长账号具有打标所需的管理员或维护者权限。
- [ ] **主线禁止直推**：开启 `Require a pull request before merging`（或等效 Ruleset 禁止直接 `git push origin main`），所有变更必须经 PR 合入。
- [ ] **强制通过 CI 门禁**：开启 `Require status checks to pass before merging`，将 `validate-test-build` 设为必需检查项（建议同时开启 `Require branches to be up to date before merging`）。
- [ ] **禁止管理员绕过与自动合并**：勾选 `Do not allow bypassing the above settings`（含管理员同样受控），严禁使用 `--admin` 强合或开启自动合并。
- [ ] **禁止强推与删分支**：禁止对 `main` 执行 force push 或删除主分支。

### 标准操作步骤（单 PR 完成）

1. **准备纯数据分支**：在独立数据分支中修改 `src/data/cars.json`、新增合规 `public/images/.../*.webp`，并可同步更新 `docs/HANDOFF.md` 记录本次核验依据与变更范围。
2. **本地预检**：运行四组校验与目录比较，确认无业务语义错误且差异与预期完全一致：
   ```powershell
   py -3 -B -X utf8 scripts/validate_cars.py
   py -3 -B -X utf8 scripts/catalog_guard.py compare origin/main
   ```
3. **发起 PR 并核对 Job Summary**：
   - 普通待核验数据补录与新增图片（仅 `INFO` 项）：CI 直接返回 `PASS`。
   - 涉及已核验车型修改、整车转已核验、补充已核验车型链接/证据图或修正碰撞报告字段（仅 `MANUAL_REVIEW_CODES` 且零硬红线）：CI 自动在 **Job Summary** 输出逐项前后对照表并停在 `BLOCKED_REVIEW_REQUIRED`；如变更超过 80 条或含截断长字段，先在本地运行 `catalog_guard.py compare origin/main --json` 核对全量原文。
4. **站长确认与放行**：
   - 站长在 GitHub PR 页面核对原始证据、适用年款/配置与 Job Summary 前后对照表；
   - 确认无误并解决审查人的修改请求后，由站长使用管理员或维护者账号为该 PR 的最新提交添加标签 **`maintainer-approved-high-risk`**（自动触发 `pull_request` `labeled` 重新检查并返回 `PASS_MANUAL_REVIEW`），随后手动合并（若合并前又推了新提交，须复核后移除并重打标签）。
   - **严禁**自动合并或使用 `--admin` 绕过分支保护；合并后仍按常规流程核对主线 CI 与官网线上展示。

### 整车核验与已核验资料的业务质量要求（不变）

审批仪式精简后，以下数据质量底线依然严格生效：

- **整车核验**：仅当整车档案的基础硬件、国内适用年款与具体配置、参考链接或本车证据图均已逐项查实且通过 `validate_cars.py` 四组红线校验时，方可改为 `community-verified` 并填写 `verifiedAt`；部分采纳、单张图片、群友投稿或海外送测均不能自动推导国内全系标配。
- **已核验纠错与报告更正**：必须在 PR 描述或 `docs/HANDOFF.md` 写明可复核的公开官方依据（配置表页码/URL、官方报告链接），保留历史碰撞报告归属与既有署名，未知项保持未知。
- **短气帘红线**：`curtainType === "short"` 永久禁止挂载 `standard-curtain-airbag` 标签（由 `validate_cars.py` 硬拦截）。

### 历史一次性专项归档说明

早期为单个批次在代码与策略中硬编码的 5 项一次性范围（`ciasi-d19-1016-model-correction`、`verified-config-20261219`、`verified-camry-20261220`、`verified-rav4-photo-20261224`、`verified-sylphy-spec-20261225`）均已完成发布并失效，对应死代码与离线签验脚本已于 P0-PR2 清理；完整历史记录见 Git 提交历史与[交接归档](../HANDOFF-ARCHIVE.md)。
