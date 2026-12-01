---
name: yuuu-san-pv
description: >-
  雨伞PV。制作或改版网页端音乐与节奏驱动的动态平面 MV、角色 PV、歌词动画及卡点视觉短片时使用（含专属剧情立绘 MV 与通用换人模板 PV）。当用户只给出一句话需求、需要补齐音频与歌词时间轴或按分镜、标杆试拍与物理隔离分批流程推进商业级成片时触发。不用于普通网站、落地页或产品应用界面（交由 yuuu-san-design）。
---

# 雨伞PV

以日本商业级动态平面（Motion Graphics）MV 导演方式，在网页端制作帧级卡点、高反差视觉极性与词面图形隐喻的 PV / MV 成片。

## 核心制作准则

- **纯成片导向**：95% 工程精力投入 16:9 舞台演出本体；仅保留悬停显现的极简控制细条，不做冗余抽屉或移动端双套界面（`?capture=1` 时彻底隐藏播控）。
- **拒绝贴纸与黑底横幅**：优先精密光影/景深层次与排版动力学；禁止多镜共用同一布局外壳，禁止整句静态黑/红底横幅字幕占比超过 20%。
- **真音频人声对齐优先**：实听音频核对逐句唱词与人声真实开口秒数；未获用户明确许可，绝不擅自降级为合成音效与抽象短词。
- **物理隔离弹性分批**：先冻结共享底座，再先产 2–3 镜标杆样片定调，后续按乐段弹性拆为 3–6 镜/批，经干净上下文（Subagent 或单批工单）实现；严禁把 20+ 镜整包扔给单次执行。
- **三层真审片闭环**：脚本 L0 对账 + 批间高清联络表/转场连帧条/全尺寸原图 + 标杆与终片 720p/30fps 带原声动态预览（禁仅凭缩略图或无控制台报错放行）。

## 按阶段读取参考与协同技能

| 阶段 | 读取参考 | 协同技能与脚本 |
|---|---|---|
| 0. 需求对齐与模式分流 | [需求追问与分镜规格](references/brief-and-storyboard.md) | 缺音频/歌词或需求模糊时先调用 `yuuu-san-ask` 分轮对齐 |
| 1. 分频测绘与逐镜分镜 | [需求追问与分镜规格](references/brief-and-storyboard.md) | 运行 [analyze_audio.py](scripts/analyze_audio.py) 与 [audit_pv.py](scripts/audit_pv.py)；可选 `yuuu-san-roundtable` |
| 2. 演员立绘或模板融景 | [演员与资产制片](references/asset-production.md) | 模式 A 使用宿主的生图工具并运行 [prep_assets.py](scripts/prep_assets.py)；模式 B 走单图融景 |
| 3. 底座、试拍与隔离分批 | [动态平面语法与架构](references/motion-grammar.md) | 每批必跑 [audit_pv.py](scripts/audit_pv.py) 与 [capture_preview.py](scripts/capture_preview.py) 检查联络表和转场连帧条 |
| 4. 合片终审与视频导出 | [审片与导出指南](references/review-and-export.md) | 运行 [capture_preview.py](scripts/capture_preview.py) `--mp4` 实听实看；按需调用 `yuuu-san-roundtable` |

## 五阶段制片流水线与闸门

仅当用户明确指令“直接全自动做完”时，才跳过人工停顿闸门；即便全自动执行，内部仍须严格跑完分镜、标杆样片、物理隔离分批与三层审片。

### 阶段 0 · 需求对齐与模式分流
1. 判定制作模式：**模式 A（专属剧情立绘 MV）** 或 **模式 B（通用换人/单图模板 PV）**。
2. 核对本地真实音轨与歌词时间戳；缺关键项时交由 `yuuu-san-ask` 按[需求与分镜规格](references/brief-and-storyboard.md) 6 项清单分轮问清并定案。
- **完成条件**：模式（A/B）、音轨、歌词校对方式、核心母题、节奏模式与交付形态已书面定案。

### 阶段 1 · 分频测绘与逐镜分镜 【闸门 1】
1. 运行 [analyze_audio.py](scripts/analyze_audio.py) 提取低频鼓点、人声中频激活区与真空断拍窗，并**实听音频核对完整逐句唱词与人声开口秒数**（严禁漏句）。
2. 按每 2–4 秒一个独立 `Scene`，编制带 `energyTier (E1/E2/E3)`、`motifAnchor` 与 `layoutArchetype` 的分镜脚本，通过防平庸 6 门槛与 [audit_pv.py](scripts/audit_pv.py) 校验（高风险长曲可选先出文字带声 Animatic）。
- **完成条件**：完整分镜表与校验通过报告已交付，明示**尚未创建工程目录**，默认在此停顿等用户确认。

### 阶段 2 · 资产制片（模式 A 设【闸门 2】 / 模式 B 跳过资产制片并进入阶段 3）
- **模式 A（专属立绘）**：按角色设定锚定段生 10–14 张高反差纯色底立绘（含双表情差分与核心道具），运行 [prep_assets.py](scripts/prep_assets.py) 抠图并出 `contact_sheet.png` 联络表，自检无文字毛边后在此停顿等用户验收 **【闸门 2】**。
- **模式 B（通用单图模板）**：跳过批量 AI 生图，保留用户示例立绘并应用运行时环境融景与非对称裁切规范，直接进入阶段 3。

### 阶段 3 · 底座冻结、标杆试拍与物理隔离分批
1. **3.0 底座冻结**：一次落盘 `tokens.css`、共享 `motionPresets`、纯原子 `primitives.js`（禁含整屏布局外壳）、容器沙箱与全量占位 `manifest.js`。
2. **3.1 标杆试拍（Hero Slice）【模式 A 闸门 3 / 模式 B 闸门 2】**：先实现 2–3 个跨极性代表镜（含 1 暗调留白 + 1 高能爆发），用 [capture_preview.py](scripts/capture_preview.py) 输出 1:1 全尺寸原图与 720p/30fps 带原声短片，交付用户绿灯确认视觉质感上限。
3. **3.2 物理隔离弹性分批（批间不打断用户）**：按乐段主切并按密度熔断（留白段 5–6 镜、高密副歌 3–5 镜、全片约 4–5 批；4s 内高速闪切组与强 Match Cut 豁免拆断）。每批仅向干净上下文（Subagent 或单批工单）投喂[最小导演设定包](references/motion-grammar.md#3-底座冻结与最小导演设定包)，写完即跑 `audit_pv.py` + `capture_preview.py`（`--sheet` 和 `--filmstrip`）核对 6–9 格高清联络表与 `[-2,0,+2,+10]` 连帧条，过关才开下一批。
- **完成条件**：全片 Scene 接入时钟且每批均通过 L0 对账与高清联络表/连帧条自检。

### 阶段 4 · 合片终审、圆桌盲审与终版导出
1. 运行 [capture_preview.py](scripts/capture_preview.py) 输出跨批接缝连帧条与全片 720p/30fps 带原声预览 MP4（或实机连播），核验三项回归指标。
2. 若用户要求深度评审，移交需求、分镜与关键帧图至 `yuuu-san-roundtable` 盲审返修；按需导出 1080p/60fps 高清成片。
- **完成条件**：三项量化回归指标全部达标，交付网页工程及所需视频成片与实测验证记录。
