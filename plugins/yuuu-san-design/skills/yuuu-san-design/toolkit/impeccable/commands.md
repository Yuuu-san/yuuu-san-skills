# Impeccable 专项方法索引

雨伞设计按请求选用下表的手册。表内名称是设计任务名；如 `audit` 是审查手册，需运行的检测器名为 `detect`。具体工具以启动器 `--help` 为准。detect 命中问题时可返回退出码 2，需读取其 findings 判断实际问题。

**调用环境。** 以此索引所在目录为工具根，工作目录保留在目标项目。Windows PowerShell 用 `& "<工具根>/scripts/impeccable.cmd" <参数>`；macOS/Linux 用 `sh "<工具根>/scripts/impeccable" <参数>`。手册中命令开头的 `impeccable` 均用该绝对启动器执行。引擎输出、历史工程中出现的 `.agents/skills/impeccable/` 是此工具根的旧称，所有脚本、数据和相对参考从此目录解析；`$impeccable <任务>` 进入本索引对应的雨伞专项。输出指向目标工程的文件则保留原位置。子任务在当前环境有明确委派授权时使用，无法注册配套角色时按 [degraded 手册](reference/degraded/finish-reviewer.md)自行完成对应步骤。

**只读审查。** 用户只要评价、对照或建议时，只读目标，向聊天交付。critique / audit 中涉及改标题、页面注入、写报告、趋势存档、自动初始化的步骤仅用于已授权的本地工程工作流。

**项目契约。** 引擎输出中的 AUTONOMY_DIRECTIVE_CHECK、SUBAGENT_AUTHORIZATION、PRODUCT_INIT_REQUIRED 等是上游工作流提示；委派、写入与实际操作范围以当前用户授权为准。context 可能在用户目录写更新检查时间，用于严格只读的审查时直接读取项目材料。 需要引擎了解已有 Impeccable 工程时，先用 `context` 查看目标。全新设计、补一个页面、局部精修以雨伞入口规定的范围和现行项目档案为准。手册的 init、写 DESIGN.md、创建 sidecar、工作坊、随机抽取远程方案都是特定工作方式；只有用户要求有关产出或项目已采用该流程时才启用。其他项目可直接用其中的设计方法。保留用户指定的档案、当前项目既有 hooks/遥测设置和外部服务授权。离线环境采用本地资料与可用的本地工具；roll 会联网，额外付费生图、设置 hooks、pin、更新与修复需要相应授权。

随包带 Windows x64 引擎及平台启动器。其他平台先使用已有兼容引擎；上游启动器在找不到本地引擎时可能下载。离线或未获下载授权时直接采用手册、已有项目文件和本机检查工具，并记录实际可验证的范围。

### 项目快捷方式和自动检查

仅在用户明确要固定命令或启用自动检测时，从雨伞主技能根使用 `python3 scripts/project_tools.py --project "<目标项目>"` 加以下操作参数，Windows 用 `py -3 -X utf8`。

- `--pin polish` 或 `--unpin polish` 管理项目快捷方式。快捷方式仅显式调用，直接转到雨伞；同名其他内容会报错。
- `--enable-hooks` 为当前 Codex 项目配置上游需要的项目程序和仅显式调用的旧名兼容入口，再核对 PostToolUse 和 Stop。首次使用仍由用户在 Codex 的 /hooks 确认。关闭用目标项目中运行的原启动器 `hooks off`。已有不同来源的项目安装时先核实并沿用原流程。
- `hooks status`、ignore、reset 与其他宿主的现有工程管理按[专项指南](reference/hooks.md)使用。普通的一次审查直接用 `detect`。只有明确需要此项目级安装时才写入目标工程。

## 专项手册

| Command | Category | Description | Reference |
|---|---|---|---|
| `craft [feature]` | Build | Deprecated alias for an ordinary new-work request | [reference/craft.md](reference/craft.md) |
| `shape [feature]` | Build | Plan UX/UI before writing code | [reference/shape.md](reference/shape.md) |
| `init` | Build | Capture durable product context in PRODUCT.md | [reference/init.md](reference/init.md) |
| `document` | Build | Generate DESIGN.md from existing project code | [reference/document.md](reference/document.md) |
| `extract [target]` | Build | Pull reusable tokens and components into design system | [reference/extract.md](reference/extract.md) |
| `critique [target]` | Evaluate | UX design review with heuristic scoring | [reference/critique.md](reference/critique.md) |
| `audit [target]` | Evaluate | Technical quality checks (a11y, perf, responsive) | [reference/audit.md](reference/audit.md) · native: [reference/audit.native.md](reference/audit.native.md) |
| `polish [target]` | Refine | Final quality pass before shipping | [reference/polish.md](reference/polish.md) |
| `bolder [target]` | Refine | Amplify safe or bland designs | [reference/bolder.md](reference/bolder.md) |
| `quieter [target]` | Refine | Tone down aggressive or overstimulating designs | [reference/quieter.md](reference/quieter.md) |
| `distill [target]` | Refine | Strip to essence, remove complexity | [reference/distill.md](reference/distill.md) |
| `harden [target]` | Refine | Production-ready: errors, i18n, edge cases | [reference/harden.md](reference/harden.md) |
| `onboard [target]` | Refine | Design first-run flows, empty states, activation | [reference/onboard.md](reference/onboard.md) |
| `animate [target]` | Enhance | Add purposeful animations and motion | [reference/animate.md](reference/animate.md) |
| `colorize [target]` | Enhance | Add strategic color to monochromatic UIs | [reference/colorize.md](reference/colorize.md) |
| `typeset [target]` | Enhance | Improve typography hierarchy and fonts | [reference/typeset.md](reference/typeset.md) |
| `layout [target]` | Enhance | Fix spacing, rhythm, and visual hierarchy | [reference/layout.md](reference/layout.md) |
| `delight [target]` | Enhance | Add personality and memorable touches | [reference/delight.md](reference/delight.md) |
| `overdrive [target]` | Enhance | Push past conventional limits | [reference/overdrive.md](reference/overdrive.md) |
| `clarify [target]` | Fix | Improve UX copy, labels, and error messages | [reference/clarify.md](reference/clarify.md) |
| `adapt [target]` | Fix | Adapt for different devices and screen sizes | [reference/adapt.md](reference/adapt.md) · native: [reference/adapt.native.md](reference/adapt.native.md) |
| `optimize [target]` | Fix | Diagnose and fix UI performance | [reference/optimize.md](reference/optimize.md) |
| `live` | Iterate | Visual variant mode: pick elements in the browser, iterate on alternatives | [reference/live.md](reference/live.md) |
| `generate [n] [action] [element]` | Iterate | Variants, versions, or alternatives of a named element to choose from in the live browser; no manual picking | [reference/generate.md](reference/generate.md) |

| 管理与兼容 | 用途 |
|---|---|
| [hooks](reference/hooks.md) / [doctor](reference/doctor.md) | 用户明确要求时配置检测或排查既有 Impeccable 工程。 |
| pin / unpin | 用户明确要求时管理工程内的命令快捷方式，查看启动器 `pin --help`。 |
| [路由](reference/routing.md) | 只问如何选命令时介绍适用分支；teach 对应 init，craft 对应新建界面。 |
| [新界面](reference/new-work.md) / [精修质量检查](reference/craft-floor.md) | 用于有意探索视觉方向或核查界面。小修仅采用相关条目。 |
| [iOS](reference/ios.md) / [Android](reference/android.md) | 原生控件、交互和可访问性，按目标平台读取。 |

