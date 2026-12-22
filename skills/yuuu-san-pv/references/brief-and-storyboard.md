# 需求折叠、声学测绘与隐藏分镜规格（v2）

本参考指导 **阶段 0（声学测绘与后台编排总谱）**。核心原则是：**把“剧本与分镜的严谨度”锁在后台 JSON 与机械门禁中，把“需要人类拍板的交互”折叠为看图选风格。**

---

## 1. 极简启动与禁止过拟合

- 仅当缺失音轨、歌词或示例立绘时向用户一次性索取；**严禁连续多轮抽象文字问卷**。
- **移除旧版单一审美偏置**：不得擅自把任意曲目套入“寒夜测绘室 / 工业图纸 / 准星推子 / 固定四角边框”母版；须先从曲风出发匹配 3–4 套差异化画风包供 **Styleframe 选图**。
- 若用户明确未提供音频且同意无声模板演示，须在交付时明确标注 `silent visual template preview`，绝不伪造假音轨。

---

## 2. 声学测绘与自动生成编排骨架

```powershell
python -B -X utf8 "<SKILL_DIR>/scripts/analyze_audio_v2.py" "<audio>" --lrc "<lyrics.lrc>" --style "<stylePackId>" --out "<scratch>/audio_v2.json" --draft-out "<project>/arrangement.json"
python -B -X utf8 "<SKILL_DIR>/scripts/audit_pv_v2.py" --l0 "<project>/arrangement.json"
```

- `analyze_audio_v2.py` 自动完成：FFmpeg 22050Hz 单声道解码 → 自相关 BPM 估算与低频冲击峰提取 → `E1/E2/E3` 能量分层 → 解析 `.lrc` 歌词时间轴 → 输出直接过 L0 门禁的 `arrangement.json` 初稿。
- 若无 `.lrc`，由 AI 结合人声能量峰补全逐句唱词与起止秒数后再跑 `--l0`。

---

## 3. 后台 `arrangement.json` 隐藏导演契约（不甩给用户通读）

每个镜头对象需完整声明（全部文本/参数数据驱动，积木代码禁止写死单曲歌词）：

- `id`、`startSec`、`endSec`、`startFrame`、`endFrame`
- `spaceId`（独立场景空间 ID）、`blockId`（14 标准积木之一）、`shotScale`（`ENV | WS | MS | CU | ECU`）
- `actorPresence`（`none | left-third | right-third | center-cu | eye-slit`）
- `motifAnchor`（具体词面视觉意象锚点，必填）
- `lyrics`、`kicker`、`bgWord`、`subLatin`、`splitPhrase`（`{ first, second, splitAtSec }` 两段式卡拍显影）
- `bgAsset`（16:9 满幅背景路径）、`propAsset`（可选透明道具/前景遮挡路径）

### L0 机械防平庸硬门槛（未通过则由 AI 内部自动重写）

1. **纯环境/意象空镜（`ENV`）≥ 15%**：人物必须按节奏退场，把空间与道具交还给歌词意境。
2. **远/中景（`WS / MS`）≥ 20%**，且 **特写（`CU / ECU`）≤ 25%**（短片原型 `mode: "prototype"` 放宽至 `≤ 35%`）。
3. **居中构图（`center-cu`）≤ 45%**：优先三分法非对称构图与前景遮挡。
4. **空间丰富度**：短片原型 ≥ 5 个独立 `spaceId`、完整长片 ≥ 9 个独立 `spaceId`；任意连续 **5 镜滑窗**内同一 `spaceId` **≤ 2 镜**。
5. **零同景别连撞**：连续 **3 镜**禁止使用相同 `shotScale`；严禁出现旧版固定 `shell` 外壳标记。
