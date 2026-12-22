# Live2D 离线表演与 PV 融合规范（可选分支）

仅当用户提供 Live2D 模型（`.model3.json` 或模型目录），且已完成阶段 0–2 静态 PV 本体的场景与镜头节奏确认后，才在 `render_sandwich.mjs` 通过 `arrangement.live2dActor` 或 `--live2d` 启用并执行本规范；纯静态立绘 PV 跳过全部内容。

从配套的 `PV-Generate` 工程根目录运行本分支的命令。先读工程内的 `AGENTS.md`，核对环境、编译、纹理缓存和模拟顺序。

---

## 闸门 1 · 新模型可视化体检与档案建立（禁止盲猜参数）

不同绑骨师导出的参数区间、正负方向、互斥开关与画布比例差异极大。更换任何新模型前，必须先跑离线体检拼图并建立该模型的独立配置档案，未完成体检前禁止直接编舞或出片。

### 1.1 运行体检与动作目录生成
```powershell
node scripts/render_actor_lab.mjs --model "<modelDir>" --calibrate-poses --catalogue-actions --out-dir exports/actor-lab/calibration
```
（先按 `AGENTS.md` 确保 Node 与 `.venv` 可用；`render_actor_lab.mjs` 支持同次运行同时生成姿态标定与动作图鉴，调试阶段默认 `--max-tex 2048`。）

### 1.2 必看拼图与 5 项实测标定
用 `read_file` 目视查看生成的 `pose_calibration.png`、`action_catalogue_actions.png`、`action_catalogue_posture.png`，并对照 `capabilities.json` 逐项核实：

1. **前倾与躯干正负号 / 解锁开关**：确认前倾参数真实范围与正负方向（`+1` 或 `-1`，不能默认 `+1` 为前倾），并排查是否存在锁定开关（如某些模型需将特定 `Key*` 置 `0` 才允许前倾），将解锁键写入 `defaultParams`。
2. **闭嘴衰减参数联动**：确认模型是否包含类似 `ParamSilence` 的默认闭嘴权重；`live2d-adapter.ts` 已自动按 `max(0, 1 - mouthOpen * 1.4)` 联动，若模型使用非标准命名需在适配前确认。
3. **内置动作分类与开关原则**：按体检实测区分两类参数再写入 `actions`——
   - **图层显隐开关类动作**（如手势切替、换臂/持物部件显隐等离散开关）：**只允许给 `0` 或 `1`**，严禁用小数制造半透明鬼影；
   - **可叠加渐变动效**（如泪光、星眼、腮红、发光循环等连续权重参数）：可按平滑包络（`0..1`）渐变驱动。
   同时筛选不会遮挡歌唱口型的可用手势，避免遮脸过长。
4. **多骨节链条限幅**：尾、耳、长飘带等串联骨骼角度会逐级放大，在 `tailSwayRange` 中收敛为轻柔区间（参考默认 `[0.06, 0.10]`），防止横翘穿帮。
5. **全身画布锚点与 PV 站位倍率**：结合 `render_actor_lab.mjs` 打印的模型逻辑画布尺寸（`baseModelWidth x baseModelHeight`），在模型原画全身图或传入中立全身 `perf`（`cameraTrack` 设为 `scale: 1.0, yNorm: 1.0`、无 `pivotFromBottomNorm` 裁切）渲染出的未裁切全高图上，量取双瞳中心到模型画布底边的垂直距离占比 `(画布总高 - 眼线距顶Y) / 画布总高`，写入 `rigAnchor.eyeLineFromBottomNorm`（`0..1`，未标定时默认回退 `0.78`）；再结合 `pose_calibration.png` 第 1 格 `Neutral` 预备适配 PV 半身模板的 `pvAnchor`（`baseScale`、`pivotFromBottomNorm`、`presenceAdjust`）。

### 1.3 落盘模型配置档案
在工程的 `profiles/live2d/<model>.profile.json` 保存本模型标定结果，既有档案可用于核对字段结构。
- `rigAnchor`：仅放模型本体几何（`eyeLineFromBottomNorm`、`forwardLeanSign`）。
- `pvAnchor`：仅放适配 PV 镜头模板的缩放与偏移（`baseScale`、`pivotFromBottomNorm`、`presenceAdjust`），引擎会仅在 PV 中读取 `pvAnchorOverride`，避免撑爆独立 Actor Lab 预览。
- `defaultParams` / `tailSwayRange` / `actions`：模型专属默认解锁键、链条限幅与语义动作参数映射（未配置的参数不得凭空下发）。

**完成条件**：3 张体检拼图已 `read_file` 核验，`capabilities.json` 与 `profiles/live2d/<model>.profile.json` 均已落盘。

---

## 闸门 2 · 音频分离与导演级歌唱表演生成

### 2.1 执行表演轨生成
```powershell
.\.venv\Scripts\python.exe scripts/gen_actor_performance.py `
  --audio "<audio>" `
  --arrangement "<project>/arrangement.json" `
  --capabilities "exports/actor-lab/calibration/capabilities.json" `
  --profile "profiles/live2d/<model>.profile.json" `
  --out "<out>/actor_performance.json"
```

### 2.2 表演编排与剪辑语法原则
- **去高频拍点抖动**：禁止用高频正弦波随鼓点猛晃；用 `demucs` 干声分离（带本地缓存与 DSP 兜底）驱动非对称口型与五元音分布，用乐句级全身姿态原型过低频（`0.44–0.62 Hz`）临界阻尼二阶弹簧与 `胯 → 胸 → 身 → 头` 链式传导延迟。
- **调动全身关节、克制前倾**：同步编排腰扭、胸膛、胯部、肩部与扩胸；前倾常态维持低幅度（约 `0.04–0.12`），仅在高潮或贴近倾诉段拉高。
- **稳住眼神（VOR 锁眼）**：绝大部分歌唱时间锁定镜头视角并通过 VOR 反向补偿抵消转头漂移；只在安静乐句间隙安排克制的 5 帧快速扫视定格，配合非对称眨眼（4 帧闭 → 1 帧停 → 7 帧缓出睁）。
- **显隐开关严卡硬切镜边界**：任何图层显隐开关类 `actions` 必须严格对齐 `arrangement.json` 场景硬切帧 `[startFrame, endFrame)`，在切镜瞬间以满值 `1.0` 进入并保持 `0/1`，**严禁在镜头中途突然抬手/放手或传入中间小数**；可叠加渐变动效（如泪光、星眼）可使用平滑包络。
- **眼部特写自动限幅**：遇到 `ECU` / `eye-slit` 镜头时，自动把头身晃动压回 `±3°` 内，防止双眼滑出窄缝。

### 2.3 量化验收判据与不达标处理（不达标禁止进 PV 合体）
核对脚本打印到标准输出的 `metrics` 统计 JSON（必要时保存日志核对）：
- `headSpeedP95DegPerSec <= 25.0`（防止机械急晃）：超标时降低头部摆动幅值或收紧平滑滤波截止频率后重跑；
- `gazeCenterPct >= 80.0`（防止眼神乱飘）：未达标时减少静默段扫视次数或缩短扫视持续帧数后重跑；
- `silentMouthClosedPct >= 95.0`（防止休止期口型漏张）：未达标时核查干声分离质量（必要时检查人声门限或重建缓存）后重跑；
- `activeActions` 中每段起止帧严格对齐 `arrangement.json` 对应场景的 `[startFrame, endFrame)`：未对齐时修正动作边界映射后重跑。

**停止门槛**：以上 4 项任一经调参重跑仍未达标，**立即停止进入闸门 3 合体**，回头排查音频分离轨或 `capabilities.json` / `profile` 映射。

---

## 闸门 3 · 真 PV 合体抽帧、预览验收与成品导出

纯灰底 Actor Lab 仅用于标定与物理确定性回归；动作自然度、人物占比与切镜手势**必须在真实 PV 场景内验收**。

### 3.1 抽帧与带声预览验收
```powershell
# 1) 快速抽取代表帧（380,638,874,1045 仅为占位示例，请按实际 arrangement.json 各场景中帧替换）
#    启用 --live2d 或 arrangement.live2dActor 时会同时导出 fXXXX_preview.png、fXXXX_fg.png、fXXXX_actor.png
node scripts/render_sandwich.mjs --project "<project>" --live2d "<modelDir>" --perf "<out>/actor_performance.json" --actor-profile "profiles/live2d/<model>.profile.json" --check-frames 380,638,874,1045 --max-tex 2048 --out-dir "<out>"

# 2) 生成带原声 PV 预览成片与合体拼图 pv_verify_sheet.png
node scripts/render_sandwich.mjs --project "<project>" --live2d "<modelDir>" --perf "<out>/actor_performance.json" --actor-profile "profiles/live2d/<model>.profile.json" --preview-only --max-tex 2048 --out-dir "<out>"
```
（最终锚点参数覆盖优先级为：`perf.anchorOverride < perf.pvAnchorOverride < arrangement.live2dActor.anchorOverride < --actor-profile`；若 `actor_performance.json` 已写入对应档案且无额外覆盖，可省略 `--actor-profile`。）

**目视必查清单**（用 `read_file` 检查 `check_frames/f*_preview.png`、`check_frames/f*_actor.png` 及 `pv_verify_sheet.png`）：
- `WS / MS / CU / ECU` 各景别人物占比合适（`left-third` / `right-third` 不偏小，`eye-slit` 双眼居窄缝中心）；
- 人物直接在原生 WebGL 中缩放渲染，眼部特写边缘锐利不糊，且 `fXXXX_actor.png` 透明边缘无黑边/截断错位；
- 开关类手势切换严丝合缝落在切镜边界，无半透明鬼影手；渐变动效过渡自然；
- 边缘光（Rim）与环境染色正常融入场景。
- **调整口径**：人物偏小或位置微偏时，只调整 `profiles/live2d/<model>.profile.json` 中的 `pvAnchor` 后重新生成/预览，**不得改动 PV 积木代码**。

### 3.2 完整三明治并行出片（成品）与终验门禁
```powershell
node scripts/render_sandwich.mjs --project "<project>" --live2d "<modelDir>" --perf "<out>/actor_performance.json" --actor-profile "profiles/live2d/<model>.profile.json" --full --max-tex 4096 --out-dir "<out>"
```
在配置 `arrangement.live2dActor` 或传入 `--live2d` 时，除常规 `01_preview_with_actor.mp4`、`02_layer_bg.mp4`、`03_layer_fg_alpha.mov`、`04_layer_fx_screen.mp4` 与 `05_actor_keyframes.json` 外，会自动多出 **`03b_layer_actor_alpha.mov`**（ProRes 4444 真透明人物轨），且 `bg / fg / fx` 通道保持懒加载零 Live2D 显存开销（正式出片遵循 `AGENTS.md` 第 0 帧顺序步进确定性要求）。

**完成条件（`--full` 后必查 3 项，全部通过方可交付）**：
1. 对新导出的 `<out>/01_preview_with_actor.mp4` 补跑 `audit_pv_v2.py --l0 "<project>/arrangement.json" --l1 "<out>/01_preview_with_actor.mp4" "<project>/arrangement.json"`，确认 **`0 FAIL`**；
2. 用 `ffprobe` 校验含 `03b_layer_actor_alpha.mov` 在内的全部 5 路视频帧数、帧率（60fps）与分辨率（1920×1080）严格一致，且 `03_layer_fg_alpha.mov` 与 `03b_layer_actor_alpha.mov` 均为 `prores / 4444 / yuva444p12le`（含 Alpha 通道）；
3. 用 FFmpeg 抽取 `03b_layer_actor_alpha.mov` 代表帧叠灰白棋盘格（或核验 `--check-frames` 产出的 `fXXXX_actor.png`），`read_file` 目视确认透明通道边缘无黑边、锯齿或半透鬼影。

---

## 停止边界与后续扩展（Level 2）

- **何时停止**：源模型目录只读损坏、`capabilities.json` 中核心 `tier1` 必含参数缺失无法映射（如 `headX` / `headY` / `headZ` 或 `mouthOpen` 缺失导致无法驱动基础头动或歌唱口型）、或 `live2dcubismcore.min.js` 运行库缺失/触发授权边界时，**必须立即停止并回报阻塞与缺失字段**，不得擅自修改源模型文件、盲猜硬编码参数或绕过许可证约束。
- **Level 2 动捕接入预留**：`ActorPerformanceSpec.source` 已预留 `'level2-proxy-mocap'` 与 `'hybrid'`；后续接入 AI 参考视频演唱+人体姿态重定向时，仍输出同一 `actor_performance.json` 契约，直接复用闸门 3 的渲染与导出流水线。
