# 范式 2 积木库、三明治通道契约与动态平面语法（v2）

本参考指导 **阶段 2（积木编排与三明治分层渲染）**，默认对接 `PV-Generate`（Three.js WebGL2 + 确定性 2D 动力学排版引擎）。

---

## 1. 三明治通道渲染铁律（默认四件套 + 可选 `actor`）

每个标准积木必须对任意 `frameIndex` 与 `pass`（`preview | bg | fg | fx`，启用 Live2D 角色分支时另含可选 `actor`）给出确定性、逐像素一致的渲染输出：

| 通道 | 输出文件规格 | 必须包含内容 | 透明通道行为 |
|---|---|---|---|
| **`preview`** | `01_preview_with_actor.mp4` (`1080p60 H.264 + AAC`) | `BG + 融景示例演员 + FG + FX` | 不透明完整合成，供验收与主播录屏动作参考 |
| **`bg`** | `02_layer_bg.mp4` (`1080p60 H.264`) | 2.5D 深度背景、氛围光栅、**人物身后空间巨字** | 不透明底轨 |
| **`fg`** | `03_layer_fg_alpha.mov` (`1080p60 ProRes 4444 yuva444p10le`) | 实景前景遮挡、**身前主唱句**、透明道具、粒子 | 含人镜开放区 `alpha=0`；**挖洞镜仅洞口 `alpha=0`**；**`ENV` 空镜全屏 `alpha=255` 自动盖住中轨人物** |
| **`actor`**（可选） | `03b_layer_actor_alpha.mov` (`1080p60 ProRes 4444 yuva444p10le`) | 仅在配置 `arrangement.live2dActor` 或传 `--live2d` 时导出：独立角色本体（含局部裁切窗口）；纯静态立绘 PV 不生成此轨 | `alpha=0` 透明底仅保留角色剪影，无背景、前景道具与文字；在剪辑软件中夹在 `bg` 与 `fg` 之间组成五轨合成 |
| **`fx`** | `04_layer_fx_screen.mp4` (`1080p60 H.264`) | 纯黑底上的斜射光束、中心辉光、脉冲光晕 | 剪辑软件设「滤色 / Screen」叠于人物之上 |

---

## 2. 标准 14 积木库清单

| 类别 | 积木 ID (`blockId`) | 景别 | 核心演出与三明治行为 |
|---|---|---|---|
| **纯环境空镜** | `EnvParallaxEstablish` | `ENV` | 2.5D 景深强推 + 卡拍水滴波纹 + 竖排诗意歌词；`fg` 满屏盖幕 |
| | `EnvPropMacro` | `ENV` | 高精道具对角运动 + 轨迹丝线 + 分句排版；`fg` 满屏盖幕 |
| | `EnvLyricCanvas` | `ENV` | 2.5D 背景 + 氛围流光丝带 + 空间巨字与阶梯排版；`fg` 满屏盖幕 |
| | `CinemaTitleStamp` | `ENV` | 电影开篇/终章卡板（上下细线 + 居中片名印章）；`fg` 满屏盖幕 |
| **远/中景融景** | `ForegroundFrameStage` | `WS` | 实绘前景桌帘 1.7× 反向视差遮挡底边 + 光栅 + 右侧阶梯大字 |
| | `AsymmetricLyricStage` | `MS` | 左侧双环纹章锚定道具 + 振动金弦 + 身后横幅穿肩 + 左下阶梯大字 |
| | `SandwichDepthStage` | `MS` | 2 行错向滑移巨字穿行人物肩背之后 + 前景樱枝/柔雾压底 |
| | `QuietBreathOutro` | `WS` | 镜头温柔后拉 + 底部柔雾托底 + 宽字距诗意尾句呼吸淡出 |
| **遮罩与对比** | `WindowCutoutReveal` | `WS/MS` | `destination-out` 精准挖出 `arch / diamond / circle` 透明窗洞 + 侧边道具排版 |
| | `SplitDualityStage` | `MS` | 动态斜切双面分屏：一侧 `alpha=0` 透人，另一侧不透明版块配道具大字 |
| **特写与爆发** | `EyeSlitCinemaBar` | `ECU` | 上下不透明暗幕精准挖出宽银幕透明眼条 + 红金刻线横扫 + 上下分句 |
| | `SpotlightPulseStage` | `CU` | 顶部体积光锥 + 双层旋转星轨 + 左右错峰呼应短句 |
| | `ChorusHaloExplosion` | `CU` | 物理弹簧强推 + 旋转双层太阳轮 + 绯红错位砸字（≤2Hz 平滑光晕） |
| | `BeatImpactCut` | `CU` | 重拍弹簧冲击 + 径向速度细线 + 道具旋入 + 高密粒子（≤2Hz 防频闪） |

---

## 3. 构图配重与字效纪律

1. **禁止“小字孤挂 + 大面积黑屏”**：半屏留白区文字必须通过 `drawStackedPosterLyrics`（微标 + 装饰标尺 + 100px+ 错位大字 + 绯红印块）或纹章道具组合填满视觉重量，并用无边界羽化墨晕 `drawSoftInkWash` 保证亮底可读性，**禁止使用矩形黑底字幕条**。
2. **禁止全片重复边框**：不得全片套用统一四角花框或左上固定章号标签。
3. **仅用 SIL OFL 商用安全字库**：通过 `@font-face` 预加载 `NotoSerifSC-VF.ttf` / `NotoSansSC-VF.ttf` 并等待 `document.fonts.ready` 后再渲染首帧；禁用任何无商用授权的系统字体。
4. **光敏安全护栏**：严禁 >3Hz 的全屏黑白/高反差切换，所有爆发层使用平滑衰减径向辉光。
