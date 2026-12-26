# SafeCar Atlas 协作规则

适用于 Codex、Claude、Antigravity、Gemini、ChatGPT 及人工维护者。工具未自动载入本文件时，请主动阅读。

## 1. 必读顺序与开工核查

1. 新对话接手或切换工作树时，先读本文件和[当前交接](docs/HANDOFF.md)，再读[开发指南](DEVELOPMENT.md)开头的共同规则与任务索引（读到“章节目录”前）。按任务查对应专题和关联保护条款，涉及主站界面再读[设计规范](DESIGN.md)。运行入口见 [README.md](README.md)。仅在追溯决策、核对冲突或查旧证据时定位归档段落，日常开工不通读历史。
2. 对照本次授权、`git worktree list`、`git status --short --branch` 和相关提交核实工作树、基线及最新状态。保留他人未提交修改，在独立分支工作。交接中的建议、历史许可和旧待办均不自动授权下一步。
3. 遇到意外数据变化、可信基线缺失或恢复失败时，立即停止并说明影响。

## 2. 路径、白名单与 PR 隔离门禁

- **PR 职责隔离**：纯代码 / 纯文档 PR 严禁触碰 `src/data/` 与 `public/images/`；数据 PR 严禁混入业务代码、CI 或策略文件，但**允许同步更新 `docs/HANDOFF.md`** 记录本次变更与验收（对应 CI 规则随 P0-PR2 同步放行，落地前以现行 CI 为准）；过渡期内阶段 03-C 注册 PR 仍仅限 `scripts/approval_policy.json` 与 `scripts/trusted_approvers.pub`。
- **`backup_catalog.allowed()` 白名单约束**：`docs/development/` 下小写连字符 `.md` 专题（`docs/development/[a-z0-9-]+\.md`）已通过安全正则放行，无需逐篇登记 `PUBLIC_FILES`；新增其他受追踪文件类型前仍须核验 `scripts/backup_catalog.py::allowed()`，禁止在仓内随意新建未登记的根目录 `.md`（如 `CLAUDE.md`）、临时目录或运行库。
- **隐私与仓外隔离**：问卷收件（默认 `../.safecar-atlas-survey-inbox/`）、工作台运行目录（默认 `../.safecar-atlas-workbench-runtime`）、原始附件、AI 原件切片、凭据、私有备份、一次性令牌及审核身份严禁入库或进入构建产物；公开文档严禁写入本机私有绝对路径。

## 3. 数据、AI 与工作台安全红线

- **零幻觉与零自动入库**：禁止 AI 编造安全数据；未知不等于未配备，手册提及、单一送测与海外车型均不能单独证明国内全系标配。不得擅自更换公开 ID、删除历史碰撞报告、覆盖已核验数据或继承核验状态；禁止将候选目录复制到正式目录。
- **阶段 08 / 工作台只读边界**　AI 提取仅限仓外离线执行并经本地工作台只读并排人工采纳，绝不自动保存、自动提交或解锁 `safetyProfile`。03-C 通用审批及正式版本签发保持关闭（这两类均为 0 把可用公钥）。[专项勘误](docs/development/approvals.md#当前登记与适用范围)与[整车核验](docs/development/approvals.md#整车核验与单车签发)各限原用途，禁止互借或用于工作台。整车须另行逐车签发。`data-rollback` 冻结，离线审批私钥永不接触 AI 或 CI。
- **关键实现防踩坑**：数值等价比较须严格排除 `bool`（`True != 1`、`False != 0`）与非有限数（`NaN`/`Inf`）；`src/workbench/zhLabels.ts` 仅白名单枚举翻译，自由文本严禁套用枚举映射且 `before` 侧严禁回查新草稿元数据；短气帘（`curtainType === "short"`）永久禁止挂 `standard-curtain-airbag` 标签。

## 4. 治理权限与本机命令约定

- **严禁越权与绕过**：未经负责人明确批准，不得提交、Push、合并、部署、启用 03-C、变更平台权限或清理原始资料。**永久禁止**自动合并 PR、使用 `--admin` 绕过分支保护、修改可信基线或用破坏性 Git 操作验证恢复。
- **本机命令约定**：Windows 下日常执行 Python 使用 `py -3 -B -X utf8`（禁写 `__pycache__` 并固定 UTF-8，无需强制 `-I` 以免阻断同目录脚本导入）；CI 仍继续使用隔离虚拟环境与 `-I -B -X utf8`。Node 命令使用 `npm.cmd`。

## 5. 收尾与交接

- **每阶段收尾**先做范围相关测试和可信版本差异检查（含 `git diff --check`）。更新[当前交接](docs/HANDOFF.md)，保留日期、基线、实际改动、验证与未验项、未结风险和下一步。分清本地、合入和线上验收，跨阶段未结事项继续留在首页。完成后等待下一阶段授权。
- **历史追溯以 Git 提交为准**：不再要求每次更新交接或规范时手工将旧原文搬运进[交接归档](docs/HANDOFF-ARCHIVE.md)或[规范归档](DEVELOPMENT-ARCHIVE.md)，也不再维护逐字节 SHA-256 归档锁。现有两份归档文件仅作为历史快照只读参考保留；更新交接或长期规范时直接保持首页与专题简明、唯一、无矛盾即可，遇并行交接须合并保留双方有效进展。
- **收尾核对**相对链接、专题索引及备份白名单，运行 `py -3 -B -X utf8 -m unittest discover -s scripts/tests -p test_documentation.py`。私密材料仍留在仓外。
