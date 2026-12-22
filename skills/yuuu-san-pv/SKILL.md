---
name: yuuu-san-pv
description: >-
  雨伞pv。新建或改版网页端音乐与节奏驱动的动态平面 MV、角色 PV 或歌词视觉短片时使用（含专属剧情立绘、范式 2 曲风积木三明治模板与可选 Live2D 角色离线表演接入）。不用于普通网站、落地页或产品应用界面（交由 yuuu-san-design）。
---

# 雨伞pv v2

以 **Visual-First（选图定调 → 样片验真 → 并行出片）+ 范式 2 曲风积木三明治分层引擎**，制作商业级多景别、强环境叙事与高细节动态平面 PV / MV 成片（默认同时产出带声预览成片及可进剪辑软件合成的「后景 + 真透明前景遮挡 + 滤色光效」四件套）。

## 核心铁律

- **不把长文字分镜甩给用户审阅**：剧本、逐句命题转译与分镜表退为 AI 内部隐藏契约（`arrangement.json`），由 `audit_pv_v2.py --l0` 机械卡死结构；用户只需在 **【视觉闸门 1】3–4 张 16:9 风格定调图** 与 **【视觉闸门 2】15–20 秒带声样片** 做极简拍板。
- **严禁代码手绘复杂具象美术**：环境建筑、自然雪夜/晴空、裁缝剪、乐器、桌椅帘幕等**全部通过 AI 生图 + Oklab 绿幕抠图（`prep_prop_alpha.py`）生产满幅无死黑资产**，彻底告别简笔画与单调纯黑平底。
- **演员与世界解耦（三明治四通道 + 可选 `actor` 通道）**：即使通用换人/单图模式，也**必须**走完世界背景与透明道具制片，严禁跳过资产阶段；渲染引擎支持 `preview`、`bg`、`fg`（真透明 ProRes 4444，含空镜自动 `alpha=255` 满屏盖幕与挖洞窗）、`fx`（黑底 Screen 加光）四通道，并在启用 Live2D 角色分支（`arrangement.live2dActor` 或 `--live2d`）时新增可选 `actor`（真透明 ProRes 4444 角色轨）。
- **真音频人声对齐与商用安全字库**：依托真实音频（`analyze_audio_v2.py`）对齐拍点与歌词；所有排版仅使用 SIL OFL 商用安全字库（如 `NotoSerifSC` / `NotoSansSC`），严禁裸用系统版权字体，严禁 >3Hz 全屏频闪。

## 按阶段读取参考与脚本

| 阶段 | 读取参考 | 脚本与门禁 |
|---|---|---|
| 0. 声学测绘与隐藏总谱 | [需求折叠与隐藏分镜规格](references/brief-and-storyboard.md) | 跑 `analyze_audio_v2.py` 与 `audit_pv_v2.py --l0` |
| 1. Styleframe 选图与世界资产制片 | [世界资产与道具抠图规范](references/asset-production.md) | 宿主生图 + `prep_prop_alpha.py`（Oklab + 去绿溢色 + 8px 外扩） |
| 2. 积木引擎与三明治语法 | [14 积木库与三明治语法](references/motion-grammar.md) | `PV-Generate` 14 标准积木 + 5 套主题画风包 |
| 3. 样片试拍、并行出片与像素审计 | [双层质检与三明治导出指南](references/review-and-export.md) | `render_sandwich.mjs` 并行 GPU 导出（默认 4 路，Live2D 启用时 5 路）+ `audit_pv_v2.py --l1` + `ffprobe` |
| 可选 · Live2D 角色接入 | [Live2D 离线表演与融合规范](references/live2d-actor.md) | 仅提供 Live2D 模型且 PV 本体确认后读取：`render_actor_lab.mjs` + `gen_actor_performance.py` + `render_sandwich.mjs`（`live2dActor` 或 `--live2d`） |

## 四阶段制片流水线

v2 分层导出在配套的 `PV-Generate` 工程中运行。开始前确认工程根目录下的 `scripts/render_sandwich.mjs` 可用。本技能随附音频分析、素材处理和审片脚本。

### 改版存量旧网页 PV（兼容快速入口）
若任务是定向精修早期纯 Canvas/HTML 存量 PV，仍可使用修复版 `scripts/audit_pv.py` 与 `scripts/capture_preview.py` 定位缺陷镜并局部重渲。

### 阶段 0 · 自动声学测绘与内部编排总谱（用户零审字）
1. 接收音频、歌词（可选 LRC）与 1 张示例立绘（若用户无特定要求，最多用 1 句确认方向，**严禁 6 轮文字盘问**）。
2. 运行 `analyze_audio_v2.py` 提取 BPM、拍点、`E1–E3` 能量段并生成 `arrangement.json` 骨架；AI 在后台完成逐句意象转译、14 积木选型与多空间编排。
3. 跑 `audit_pv_v2.py --l0` 强制过门禁（`ENV ≥ 15%`、`WS/MS ≥ 20%`、`CU/ECU ≤ 25%`、居中 `≤ 45%`、独立空间 `≥ 5/9`、连续同景别 `≤ 2`），不通过则内部重写，不丢给用户看。

### 阶段 1 · Styleframe 选图 【视觉闸门 1】与世界资产补齐
1. 选 3–4 套差异化风格包，针对**本首歌首个核心真实场景**生成 3–4 张满幅无字 16:9 背景，用引擎叠入示例立绘、环境光场与安全衬线排版，输出 3–4 张 16:9 **风格定调图（Styleframes）**。
2. 每张仅附 3 行极简标签交用户盲选；用户点选 1 张后，即刻按同一画风配方补齐其余分空间 16:9 背景（**满幅饱满、严禁大面积死黑**）及 `#00FF00` 纯绿幕透明道具/前景遮挡，并跑 `prep_prop_alpha.py` 叠棋盘格目视验收无绿边。

### 阶段 2 · 样片试拍 【视觉闸门 2】
选取代表性高潮/转场段落（15–20 秒，涵盖至少 4 档景别），通过 `render_sandwich.mjs --project <dir> --full` 导出带原声预览 MP4 及三明治分层包，请用户试看动态节奏、构图密度与道具排版；局部不满意直接微调对应 `arrangement.json` 或积木参数重出。

### 阶段 3 · 全片并行出片与 L0/L1 硬审计
1. 运行 `render_sandwich.mjs --project <dir> --full` 启动并行 Chrome GPU Worker 直喂 FFmpeg（`NVENC` + `ProRes 4444`），默认输出 `01_preview_with_actor.mp4`、`02_layer_bg.mp4`、`03_layer_fg_alpha.mov`、`04_layer_fx_screen.mp4`、`05_actor_keyframes.json`；启用 `arrangement.live2dActor` 或传入 `--live2d` 时额外导出 `03b_layer_actor_alpha.mov`。
2. 必跑 `audit_pv_v2.py --l0 --l1` 验证全帧静止=0、`48×27` 大轮廓静止=0、最大频闪 `≤ 3.0Hz`，并用 `ffprobe` 与棋盘格分解拼图目视确认透明通道（含可选 `03b_layer_actor_alpha.mov`）与每镜构图全部达标后交付。

### 可选分支 · Live2D 动态角色接入（本体确认后）
- **触发前提**：仅当用户提供 Live2D 模型（`.model3.json` 或模型目录），且已完成阶段 0–2 的静态 PV 本体镜头与节奏确认后进入；纯静态立绘 PV 完全跳过本分支。
- **执行入口**：读取 [Live2D 离线表演与融合规范](references/live2d-actor.md)，依次通过「新模型可视化体检 → 音频分离与导演级编舞 → 真 PV 合体抽帧与全通道导出」三道闸门。
- **零回归边界**：保留原有三明治四件套规格，仅在配置 `arrangement.live2dActor` 或传入 `--live2d` 时，`render_sandwich.mjs` 才在 `--check-frames` 额外导出 `fXXXX_actor.png`、在 `--full` 额外导出 `03b_layer_actor_alpha.mov` 透明角色轨。
