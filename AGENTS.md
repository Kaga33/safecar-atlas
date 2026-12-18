# SafeCar Atlas 协作规则

适用于 Codex、Claude、Antigravity、Gemini、ChatGPT 及人工维护者。工具未自动载入本文件时，请主动阅读。

## 1. 必读顺序与开工核查

1. 阅读顺序：`AGENTS.md` → [交接记录](docs/HANDOFF.md)（现行基线与待办）→ [开发文档](DEVELOPMENT.md)（工程与保护细则）→ [设计规范](DESIGN.md)（主站 UI 规范）；运行入口见 [README.md](README.md)。
2. 核对本次授权范围、当前分支与 `git status --short --branch`，保留他人未提交修改，并在独立分支工作。
3. 遇到意外数据变化、可信基线缺失或恢复失败时，立即停止并说明影响。

## 2. 路径、白名单与 PR 隔离硬门禁

- **PR 绝对隔离**：纯代码 / 纯文档 PR 严禁触碰 `src/data/` 与 `public/images/`；纯数据 PR 严禁混入代码、文档、CI 或策略文件；阶段 03-C 注册 PR 仅限 `scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub`。
- **`backup_catalog.allowed()` 白名单硬约束**：新增任何受追踪文件前须先核验 `scripts/backup_catalog.py::allowed()`，禁止在仓内随意新建未登记的 `.md`（如 `CLAUDE.md`）、脚本、临时目录或运行库。
- **隐私与仓外隔离**：问卷收件（默认 `../.safecar-atlas-survey-inbox/`）、工作台运行目录（默认 `../.safecar-atlas-workbench-runtime`）、原始附件、AI 原件切片、凭据、私有备份、一次性令牌及审核身份严禁入库或进入构建产物；公开文档严禁写入本机私有绝对路径。

## 3. 数据、AI 与工作台安全红线

- **零幻觉与零自动入库**：禁止 AI 编造安全数据；未知不等于未配备，手册提及、单一送测与海外车型均不能单独证明国内全系标配。不得擅自更换公开 ID、删除历史碰撞报告、覆盖已核验数据或继承核验状态；禁止将候选目录复制到正式目录。
- **阶段 08 / 工作台只读边界**：AI 提取仅限仓外离线执行并经本地工作台只读并排人工采纳，绝不自动保存、自动提交或解锁 `safetyProfile`。03-C 通用审批及正式版本签发保持关闭（这两类均为 0 把可用公钥）。[已有中保研专项登记](DEVELOPMENT.md#当前登记与适用范围)仅限指定勘误，禁止借用于工作台或其他范围。`data-rollback` 冻结，离线审批私钥永不接触 AI 或 CI。
- **关键实现防踩坑**：数值等价比较须严格排除 `bool`（`True != 1`、`False != 0`）与非有限数（`NaN`/`Inf`）；`src/workbench/zhLabels.ts` 仅白名单枚举翻译，自由文本严禁套用枚举映射且 `before` 侧严禁回查新草稿元数据；短气帘（`curtainType === "short"`）永久禁止挂 `standard-curtain-airbag` 标签。

## 4. 治理权限与本机命令约定

- **严禁越权与绕过**：未经负责人明确批准，不得提交、Push、合并、部署、启用 03-C、变更平台权限或清理原始资料。**永久禁止**自动合并 PR、使用 `--admin` 绕过分支保护、降低 `.github/workflows/ci.yml` 测试下限（现行 `310 / 83`）、修改可信基线或用破坏性 Git 操作验证恢复。
- **本机命令约定**：Windows 下 Python 一律使用 `py -3 -I -B -X utf8`（防写入 `__pycache__` 污染工作区），Node 命令使用 `npm.cmd`。

## 5. 结束阶段

执行范围相关的测试与可信版本差异检查（含 `git diff --check`）。每阶段结束后更新 [交接记录](docs/HANDOFF.md)，写明实际变更、真实测试结果、未执行项、风险与下一步，严格区分本地验证与远端生效，等待下一阶段授权。
