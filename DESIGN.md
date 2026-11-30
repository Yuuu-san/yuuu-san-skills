# Yuuu-san Design · 雨伞设计

[中文](#中文) · [English](#english)

## 中文

雨伞设计是一个 Codex 界面设计插件。从零设计网页、给已有设置页做一次小修，或把一张参考图还原成可操作界面，都可以从同一个入口开始。它先读取产品内容、已有组件和设计决定，再根据任务选择前端设计方法、Impeccable 专项工具或 Web / Godot 组件。华年集的品牌与主题规则只用于明确采用它们的项目。

### 安装

首次安装时，在支持插件的 Codex CLI 中运行以下命令。第一条登记插件源，第二条安装雨伞设计。曾用独立设计仓库或短名 `yuuu-san` 安装的用户，请先按[旧版迁移说明](INSTALL.md#迁移旧版-cli-安装)移除旧登记。

```sh
codex plugin marketplace add https://github.com/Yuuu-san/yuuu-san-skills.git --ref main
codex plugin add yuuu-san-design@yuuu-san-design
```

安装后打开一个新会话，直接描述界面需求，也可以点名 `$yuuu-san-design`。首次使用可运行 `$yuuu-san-design-setup` 检查 Python 和 Godot 环境。脚本需要 Python 3.9 或更高版本，运行 Godot 示例还需要本机引擎。离线安装和更新步骤见[安装指南](INSTALL.md)。

### 可以怎样用

| 任务 | 可以直接这样说 |
| --- | --- |
| 设计一个新页面 | 给剧场值班经理设计班表设置页。提醒时间可选 15 或 30 分钟，保留现有品牌，并说明保存失败后怎么重试。 |
| 按参考改版 | 按这张图重做素材面板。保留原有操作，对照检查窄屏布局、选中态和键盘焦点。 |
| 只做审查 | 检查这个结账页的文案、对比度和键盘顺序。请在聊天里列出问题和依据。 |

随包提供通用设计方法、Impeccable 专项手册，以及共用设计数值的 Web 和 Godot 组件。项目有自己的设计档案时，雨伞会沿用它。需要设计品牌标志或由人亲自批注截图时，可以转入另行安装的 Logo 与 EditHere 专项。[设计入口](plugins/yuuu-san-design/skills/yuuu-san-design/SKILL.md) · [使用说明](使用说明.md)

### 随包示例

下图是 Lumina 专业创作工作区的独立 Godot 示例。它演示双预览、时间轴与属性面板如何共存；随包还提供浅色管理界面供对照。[视觉参照与截图来源](plugins/yuuu-san-design/skills/yuuu-san-design/references/visual-baselines/index.md)

![Lumina 深色工作区，含双预览、时间轴与属性面板 / Dark Lumina workspace with dual previews, timeline and properties](plugins/yuuu-san-design/skills/yuuu-san-design/references/visual-baselines/creator-dark.png)

### 许可

原创材料允许非商业自用、学习、评估和相应用途的私下修改。商用、转售及向第三方再分发须事先取得书面授权。字体、Impeccable 等第三方材料保留各自的许可。[英文许可全文](plugins/yuuu-san-design/LICENSE) · [第三方声明](plugins/yuuu-san-design/THIRD_PARTY_NOTICES.md)

## English

Yuuu-san Design is a Codex plugin for designing and reviewing product interfaces. Use it to build a page, refine an existing interaction, or reproduce a visual reference. It starts with the product’s content, components, and recorded design decisions. Each project keeps its own identity. Huanianji brand rules apply when a project explicitly adopts them.

### Install

For a first installation, run these commands in a Codex CLI that supports plugins. For a previous standalone repository registration, follow the [migration guide](INSTALL.md#迁移旧版-cli-安装). If you previously installed the plugin as `yuuu-san`, first run `codex plugin remove yuuu-san@yuuu-san` and `codex plugin marketplace remove yuuu-san` to release the old registration for the same repository.

```sh
codex plugin marketplace add https://github.com/Yuuu-san/yuuu-san-skills.git --ref main
codex plugin add yuuu-san-design@yuuu-san-design
```

Open a new Codex chat and describe the interface, or invoke `$yuuu-san-design` explicitly. On a new machine, `$yuuu-san-design-setup` can check Python and Godot availability. The scripts require Python 3.9 or later. Running the Godot examples also requires a local engine. For offline installation and updates, see the [installation guide (Chinese)](INSTALL.md).

### Example requests

| Task | What to ask |
| --- | --- |
| Design a page | Design shift settings for a theatre manager. Offer 15- and 30-minute reminders, keep our current branding, and show how to retry a failed save. |
| Reproduce a reference | Rebuild this media panel from the reference. Preserve the existing actions and check the narrow layout, selected state, and keyboard focus. |
| Review an interface | Review this checkout page for unclear copy, contrast, and keyboard order. Report the findings and evidence in chat. |

The plugin includes interface design guidance, the Impeccable toolkit, and Web and Godot components that share design tokens. It reuses an existing project design record when available. Logo production and human screenshot annotation can use the separately installed Logo and EditHere skills. The screenshot above shows the bundled Lumina Godot example, with two previews, a timeline, and a properties panel. A light management-interface sample is also included. [Design workflow](plugins/yuuu-san-design/skills/yuuu-san-design/SKILL.md) · [Visual examples](plugins/yuuu-san-design/skills/yuuu-san-design/references/visual-baselines/index.md)

### License

The original materials may be used for personal or internal non-commercial use, study, evaluation, and private modifications for those purposes. Commercial use, resale, and redistribution to third parties require prior written authorization. Third-party components and fonts retain their own licenses. [Full license](plugins/yuuu-san-design/LICENSE) · [Third-party notices](plugins/yuuu-san-design/THIRD_PARTY_NOTICES.md)
