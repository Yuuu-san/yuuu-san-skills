# 三层真审片、量化验收与成片导出

本参考指导**阶段 3.1（标杆试拍）**、**阶段 3.2（批间门禁）**与**阶段 4（合片终审、圆桌盲审与视频导出）**。

---

## 1. 三层真验收介质分层体系

机器负责确定性校验，拼图与连帧条负责AI目检构图与边缘，带原声 MP4 负责最终音画卡点与体感：

| 节点 | 必产验收物 | 检查重点与放行门槛 |
|---|---|---|
| **L0 · 全阶段每次改动** | `scripts/audit_pv.py` 红/绿退出码报告 | 时间轴无断裂重叠、查找漏录的唱词文本、相邻 `layoutArchetype` 不撞车、连续同外壳 ≤2、关键切镜与音频峰差超标告警。 |
| **Stage 3.1 · 标杆试拍** | 2–3 镜 **1:1 全尺寸单帧 PNG** + **720p/30fps 带原声预览 MP4** | **禁止缩略拼图**！实听实看暗调与高潮标杆镜的材质光影、字体锐度、缓动体感与人声对齐，用户（或全自动自检）绿灯定调后方允许进入 3.2。 |
| **Stage 3.2 · 批间内部门禁** | `batch_k_sheet.png`（**6–9 格，单格 ≥800px 宽**）+ **转场连帧条 `[-2F, 0F, +2F, +10F]`** + 1–2 张高危镜全尺寸原图 | 一眼核对相邻构图差异、发丝抠图边缘、字体压线/同色糊字、转场加速度衔接与播控无残影；有瑕疵当场返修对应单镜。默认不每批压 MP4。 |
| **Stage 4 · 全片终审** | **跨批接缝连帧条** + **全片 720p/30fps 带原声动态 MP4**（或实机网页连播） | 端到端实听实看宏观呼吸曲线（`E1` 克制留白 vs `E3` 爆发）、跨批画风统一性与首尾闭环。 |

---

## 2. 批级抽帧与带声预览命令（`capture_preview.py`）

抽帧需要 Python 3.10+、NumPy、Pillow 和本机 Chrome 或 Edge。MP4 导出另需支持 H.264 和 AAC 编码的 FFmpeg。浏览器与 FFmpeg 可通过 `PV_BROWSER_EXE` 和 `FFMPEG_EXE` 指定。要导出带原声的视频，传入 `--audio` 指定实际音轨。

```powershell
# 1) 批间高清联络表（6–9 格，单格 >=800px）+ 转场连帧条 [-2, 0, +2, +10]
py -3 -X utf8 "<SKILL_DIR>/scripts/capture_preview.py" --project "<project>" --manifest "<project>/js/engine/manifest.js" --scenes S05,S06,S07,S08 --sheet "<project>/scratch/batch2_sheet.png" --filmstrip "<project>/scratch/batch2_strip.png"

# 2) 标杆片段或全片带原声预览 MP4 (720p / 30fps)
py -3 -X utf8 "<SKILL_DIR>/scripts/capture_preview.py" --project "<project>" --audio "<project>/assets/audio/song.mp3" --manifest "<project>/js/engine/manifest.js" --start 16.0 --end 24.5 --fps 30 --mp4 "<project>/scratch/hero_preview.mp4"

# 3) 终版高清成片导出 (1080p / 60fps)
py -3 -X utf8 "<SKILL_DIR>/scripts/capture_preview.py" --project "<project>" --audio "<project>/assets/audio/song.mp3" --manifest "<project>/js/engine/manifest.js" --full --width 1920 --height 1080 --fps 60 --mp4 "<project>/export/final_pv.mp4"
```

> 若用户本机确实缺失 Chrome/Edge 或 FFmpeg，须明确说明缺失项并保留可交互网页成片与单帧截图验证，严禁伪称已导出视频。

---

## 3. 成片交付的 3 项量化回归指标

阶段 4 汇报交付前，对照以下硬指标逐项核对并如实报告实测值：

1. **硬伤归零**：连续或同段外壳复用镜数 `= 0`；整句静态黑/红底横幅字幕占比 `≤ 20%`（力争核心段 `= 0`）；脚本报告无文本缺失，逐句实听实看核对漏词、错词和重复句。
2. **音画卡点误差 `|Δframe|`**：在带原声预览中实测 ≥ 5 个关键起唱/重拍切镜点，画面切入帧与真实人声/鼓点帧差中位数 `≤ 2 帧`、最大 `≤ 4 帧`。
3. **跨批一致性与接缝返修率**：终审全片连播时，因跨批画风漂移、动效手感突变或接缝跳变而返修的镜数占比 `≤ 10%`。

---

## 4. 协同 `yuuu-san-roundtable` 盲审返修

当用户要求高标准独立复核时：
- **阶段 1 分镜会审**：将原始需求、声学锚点表与逐镜分镜表交给圆桌三席，重点盲审词面机关是否贴合唱词、防复用与 `E1/E2/E3` 呼吸感是否合理。
- **阶段 4 成片盲审**：只向未参与编码的圆桌盲审者提供**原始需求、分镜表与高清抽帧/连帧图**，逐镜挑出贴纸感、字体碰撞、跨批画风断层或松垮镜头后定向重构对应单镜，并重新抽帧复验。
