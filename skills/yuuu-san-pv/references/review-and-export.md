# 双层质检、GPU 并行渲染与三明治交付指南（v2）

本参考指导 **阶段 2（样片验收）** 与 **阶段 3（全片导出与 L0/L1 门禁）**。

---

## 1. 双层自动化门禁（`audit_pv_v2.py`）

- **L0 导演结构硬门禁**（每次编辑 `arrangement.json` 后必跑）：
  ```powershell
  python -B -X utf8 "<SKILL_DIR>/scripts/audit_pv_v2.py" --l0 "<project>/arrangement.json"
  # 30秒以内短片原型可追加 --prototype
  ```
  检查：时间轴严密连续、全必填字段非空、禁用旧版重复外壳、空镜 `ENV ≥ 15%`、远中景 `WS/MS ≥ 20%`、特写 `CU/ECU ≤ 25%`（原型 `35%`）、居中构图 `≤ 45%`、5 镜滑窗同空间 `≤ 2`、连续同景别 `≤ 2`。

- **L1 成片像素 / 大轮廓动态 / 防频闪审计**（全片导出后必跑）：
  ```powershell
  python -B -X utf8 "<SKILL_DIR>/scripts/audit_pv_v2.py" --l0 "<project>/arrangement.json" --l1 "<project>/export/01_preview_with_actor.mp4" "<project>/arrangement.json"
  ```
  执行 3 项硬核测量：
  1. 10fps 全帧平均差静止检测（`< 1.5/255` 连续 `≥ 1.0s` 判 `FAIL`）；
  2. **`48×27` 缩略格大轮廓静止检测**（过滤颗粒/网点噪点假动态，第 5 大格变化中位数 `< 3.5` 连续 `≥ 1.0s` 判 `FAIL`）；
  3. **≤3.0Hz 光敏频闪上限**（超标直接 `FAIL`）。

---

## 2. GPU 并行三明治导出（`render_sandwich.mjs`）

- 支持按项目切换且无需修改任何积木代码；纯静态 PV 保持默认四件套输出，启用 `arrangement.live2dActor` 或传入 `--live2d` 时自动追加 `actor` 透明轨（支持 `--actor-profile`）：
  ```powershell
  # 快速截取关键静帧目视核验构图（默认导出 fXXXX_preview.png + fXXXX_fg.png；启用 Live2D 时额外导出 fXXXX_actor.png）
  node scripts/render_sandwich.mjs --project projects/<name> --check-frames 60,180,300,420

  # 启动并行 Chrome GPU (ANGLE D3D11) 导出完整包（默认 4 路四件套；启用 live2dActor 或 --live2d 时 5 路导出含 03b_layer_actor_alpha.mov）
  node scripts/render_sandwich.mjs --project projects/<name> --full
  ```
- **透明捕获关键契约**：捕获 `fg` 与可选 `actor` 通道前必须下发 CDP `Emulation.setDefaultBackgroundColorOverride({ color: { r: 0, g: 0, b: 0, a: 0 } })`，编码参数锁定 `prores_ks -profile:v 4444 -pix_fmt yuva444p10le -alpha_bits 16`，确保剪辑软件无损识别 Alpha。

---

## 3. 交付前必查 3 项事实

1. **量化门禁全绿**：L0 + L1 均返回 **`0 FAIL`**，且如实报告实测平均值（平均帧差、`48×27` 中位动量、最大频闪 Hz）。
2. **FFprobe 规格核实**：确认全部导出视频（纯静态 PV 为 4 路；启用 `live2dActor` 或 `--live2d` 时含 `03b_layer_actor_alpha.mov` 共 5 路）帧数、帧率（60fps）、分辨率（1920×1080）严格一致，`03_layer_fg_alpha.mov` 与（若启用）`03b_layer_actor_alpha.mov` 均为 `prores / 4444 / yuva444p12le`。
3. **透明通道棋盘格目视验收**：用 FFmpeg 抽取每类积木代表帧（可结合 `--check-frames` 导出的 `fXXXX_fg.png` 与启用 Live2D 时的 `fXXXX_actor.png`），将 `FG`（及启用 Live2D 时的 `03b_layer_actor_alpha.mov`）叠在灰白棋盘格上与 `BG / FX / Preview` 并排拼图并 `read_file` 亲自确认：**空镜 `alpha=255` 满屏盖幕、挖洞/分屏窗 `alpha=0` 透人精准、前景道具边缘零绿边、角色透明边缘无黑边或半透鬼影**。
