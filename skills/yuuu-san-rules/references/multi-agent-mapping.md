# 多代理规则映射与单一来源（SSOT）

不同编码代理的发现路径、Frontmatter 语法与预算上限差异显著。核心目标是**每条规则正文只在磁盘维护一份**，让多代理开局零漏读、不重复加载、不产生静默语法失效。

## 主流代理规则机制对照

| 代理 | 自动发现路径 | Frontmatter 与触发机制 | 已知预算 / 限制 | 常见静默失效坑点（必防） |
| --- | --- | --- | --- | --- |
| **Google Antigravity** | `.agents/rules/*.md`（兼容 `.agent/`、`_agents/`、`_agent/` 与 `.agents/rules.json`）；沿 CWD 向上加载 `AGENTS.md` / `GEMINI.md` | 仅 `.agents/rules/*.md` 支持 `trigger:`，严格小写 `always_on` / `model_decision` / `glob` / `manual`；`AGENTS.md` 无 frontmatter | `.agents/rules/*.md` 与 `GEMINI.md` 单文件 **24,000 bytes**（含 `@[label](path)` 展开后）；常驻共享 **20,000 tokens** 总预算 | `.agents/rules/` **仅平铺扫描第一层**，子目录静默忽略；`trigger` 拼错静默丢弃；**`globs:` 必须用带引号逗号分隔字符串**（写 YAML 列表会解析失败） |
| **OpenAI Codex** | 全局 `~/.codex/AGENTS.md`；从仓库根向下遍历到 CWD 读 `AGENTS.override.md` / `AGENTS.md`（每目录最多 1 份） | 无 frontmatter 触发器；依赖子目录 `AGENTS.md` 与根索引中的阅读指针 | 合并总上限默认 `project_doc_max_bytes` = **32 KiB**（**包含全局 `~/.codex/AGENTS.md` 占用**） | 跳过空 `AGENTS.override.md`；**非空 `AGENTS.override.md` 会整份替代同目录 `AGENTS.md`**；超 32 KiB 后续截断 |
| **Claude Code** | 根与子目录 `CLAUDE.md`（支持 `@path` 启动内联展开，最多 4 跳）；`.claude/rules/**/*.md`（支持子目录） | `.claude/rules/` 支持 `paths:` **带引号 YAML 字符串列表**（无 `paths` 则常驻） | `@path` 在启动时立即展开计入上下文，不省 token | YAML 语法错会**静默退化为全局常驻**；**带 `paths:` 的文件内写 `@path` 会绕过作用域全局加载**；`paths` 写逗号字符串会失效 |
| **Cursor** | 原生读取根与子目录 `AGENTS.md`；`.cursor/rules/*.mdc` | `.mdc` 支持 `alwaysApply`（小写 `true`/`false`）、`description`、`globs`；空 frontmatter 或 `alwaysApply: false` 属合法手动 `@rule` | 按配置触发 | `.cursor/rules/` 下写 `.md` 后缀会被**直接忽略**，必须用 `.mdc` |
| **GitHub Copilot** | 原生读取根与子目录 `AGENTS.md`；`.github/copilot-instructions.md`；`.github/instructions/**/*.instructions.md` | `.instructions.md` 支持 `applyTo` glob | 按仓库与路径匹配 | 已读根 `AGENTS.md` 时勿再建重复内容的 `copilot-instructions.md` |

> **YAML 通用硬规则**：任何以 `*`、`{`、`[`、`&`、`!`、`@`、`%` 开头的 glob 或标量**必须加双引号或单引号**（例如 `globs: "*.gd, **/*.gd"`、`- "src/**/*.{ts,tsx}"`），否则会被解析为 YAML 别名或流映射而静默失效。

---

## 四种落盘蓝图与选型依据

### 蓝图 A1（默认推荐 · 五端零跳转 SSOT）

适用于同时覆盖 **Antigravity + Codex + Claude Code**（及可选 Cursor / Copilot）的绝大多数软件与游戏项目：

```text
<project_root>/
├── AGENTS.md                        # 第 0 层基线（≤60 非空行）+ 10/20 条件索引表（唯一基线源）
├── CLAUDE.md                        # 仅 1 行 @AGENTS.md（零复制导入第 0 层与索引表，无 frontmatter 噪音）
├── .agents/rules/                   # 平铺放按需层（不建 00-project.md，不建子目录）
│   ├── 10-<domain>.md               # trigger: model_decision
│   └── 20-<stack>.md                # trigger: glob
├── .claude/rules/                   # （可选）仅需 Claude 按文件自动触发 20- 时放极薄 paths 指针壳
├── .cursor/rules/                   # （可选）仅需 Cursor 按文件/语义自动触发 10-/20- 时放极薄 .mdc 指针壳
└── .github/instructions/            # （可选）仅需 Copilot 按路径自动触发 20- 时放极薄 .instructions.md 壳
```

**A1 核心约束（必守 4 条）**：
1. **五端自动吃进第 0 层**：Antigravity、Codex、Cursor、Copilot 原生注入根 `AGENTS.md`；Claude Code 通过 `@AGENTS.md` 零复制导入——开局**零额外读文件工具调用、零漏读风险**。（注：Antigravity 图形规则面板是否展示根 `AGENTS.md` 属界面显示差异，不影响运行时自动注入。）
2. **禁止建 `00` 适配器**：`.agents/rules/` 不建 `00-project.md`，`.cursor/rules/` 不建 `alwaysApply: true` 壳，`.github/` 不建重复的 `copilot-instructions.md`，彻底杜绝双重加载。
3. **`AGENTS.md` 禁写裸 `@` 与 `@[label](path)`**：因 `CLAUDE.md` 会展开 `AGENTS.md`，正文中的 `@decorator`、`@types/node`、邮箱必须用反引号包裹，且不得使用 Antigravity 专属 `@[label](path)`。
4. **索引表加条件读法**：写“若当前代理尚未自动加载对应规则，动手前先读取……”，避免 Antigravity/Claude 在已通过 `glob`/`paths` 加载后重复读取。

### 蓝图 A2（Antigravity 三件套对齐 / 已有 `00-project.md` 棕地兼容）
- **适用条件**：以 Antigravity 为绝对主力、希望在 `.agents/rules/` 集中看到完整 `00/10/20` 三件套，或已有项目已建立 `00-project.md` 且暂不迁移。
- **结构**：`.agents/rules/00-project.md`（`always_on`）+ `10-*.md` + `20-*.md`；根 `AGENTS.md` 仅放极薄条件索引；`CLAUDE.md` 首行写 `@.agents/rules/00-project.md` + **纯路径按需指针**（**绝不对 `10-`/`20-` 使用 `@path`**，否则会在启动时全量展开）。
- **明确代价**：Codex 与 Cursor 不会自动注入 `.agents/rules/00-project.md`，每次开局需多花 1 次读文件调用且存在简单任务跳过漏读风险。

### 蓝图 B（纯 Antigravity 项目）与 蓝图 C（无 Antigravity 的 Codex + Claude Code）
- **蓝图 B**：仅创建 `.agents/rules/00-project.md`、`10-*.md`、`20-*.md`（平铺第一层）。
- **蓝图 C**：根 `AGENTS.md` 放第 0 层 + 索引表；`CLAUDE.md` 写 `@AGENTS.md`；专项规则放在 `docs/rules/10-*.md` 与 `20-*.md`（或 `.claude/rules/`）。

> **棕地迁移 `GEMINI.md` 与 Monorepo 子目录**：若项目无团队成员单独用 Gemini CLI，合并已有 `GEMINI.md` 有效条款到根 `AGENTS.md` 后征询授权删除，避免与 `AGENTS.md` 重复加载。Monorepo 子包仅在确有独立框架/验证命令时增加子目录 `AGENTS.md`（严控总链字节远小于 32 KiB），并在项目根避免留置会整份覆盖 `AGENTS.md` 的非空 `AGENTS.override.md`。

---

## 蓝图 A1 与薄适配器最小样板

### 1. 蓝图 A1 根 `AGENTS.md` 样板

```markdown
# 项目约定与规则索引

> 本文件即第 0 层常驻基线（≤60 非空行）；按需专项规则见 `.agents/rules/`。

- **开工先核实**：开始任务前先读现有说明与规则，确认真实版本、主入口与验证单源。
- （……此处写入裁剪后的第 0 层项目基线，全部具体条款见模板……）

## 按需专项规则（未自动加载时动手前先读取）

| 规则文件 | 何时必须读取 |
| --- | --- |
| [.agents/rules/10-<domain>.md](.agents/rules/10-<domain>.md) | <触发场景，与 10 文件 description 一致> |
| [.agents/rules/20-<stack>.md](.agents/rules/20-<stack>.md) | 修改匹配 `<glob 模式>` 的文件前 |
```

### 2. 蓝图 A1 根 `CLAUDE.md` 样板

```markdown
@AGENTS.md
```

### 3. 可选 `.claude/rules/20-<stack>.md` 薄壳样板（禁用 `@path`！）

```markdown
---
paths:
  - "src/**/*.ts"
  - "src/**/*.tsx"
---
修改匹配上述路径的文件前，先读取并遵守 `.agents/rules/20-<stack>.md`。
```

### 4. 可选 `.cursor/rules/20-<stack>.mdc` 薄适配器样板

```markdown
---
description: "修改匹配路径文件前读取对应技术栈规则"
globs:
  - "src/**/*.ts"
  - "src/**/*.tsx"
alwaysApply: false
---
修改匹配上述路径的文件前，先读取并遵守 `.agents/rules/20-<stack>.md`。
```

### 5. 可选 `.github/instructions/20-<stack>.instructions.md` 薄壳样板

```markdown
---
applyTo: "src/**/*.ts,src/**/*.tsx"
---
修改匹配上述路径的文件前，先读取并遵守 `.agents/rules/20-<stack>.md`。
```

### 6. 蓝图 A2 根 `AGENTS.md` 与 `CLAUDE.md` 条件样板（仅选 A2 时用）

```markdown
# 根 AGENTS.md（A2 条件索引）

- 若当前代理尚未自动注入，开始任务前先完整读取基线规则：[00-project.md](.agents/rules/00-project.md)。
- 若尚未自动加载，修改 <10 触发场景> 前先读取：[10-<domain>.md](.agents/rules/10-<domain>.md)。
- 若尚未自动加载，修改 <20 文件模式> 前先读取：[20-<stack>.md](.agents/rules/20-<stack>.md)。
```

```markdown
# 根 CLAUDE.md（A2 入口——10/20 严禁写 @path！）

@.agents/rules/00-project.md

按需规则（修改对应模块或文件前读取）：
- <10 触发场景> -> 动手前读取 `.agents/rules/10-<domain>.md`
- 修改 `<20 文件模式>` -> 动手前读取 `.agents/rules/20-<stack>.md`
```
