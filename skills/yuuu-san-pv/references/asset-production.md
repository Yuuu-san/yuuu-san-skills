# 演员与资产制片指南

本参考指导**阶段 2（资产制片）**，按阶段 0 定案的模式分两条路径执行。

---

## 路径 A：专属剧情立绘 MV（10–14 张定制立绘）

当整支 MV 围绕固定主角叙事时，角色资产必须像“可随时调入不同布景的演员”，严禁带复杂实景死背景。

### 1. 角色设定锚定模板
每次生图前都在 prompt 头部原封不动地复用同一段锚定描述：

```text
[CHARACTER_LOCK]
2D Japanese modern vocaloid rock MV illustration style, crisp sharp ink linework, translucent glass-like cel shading, desaturated cool monochrome palette with vivid accent highlights. A slender character with consistent hair, eye color, outfit silhouette, and accessories.
[BACKGROUND_LOCK]
Isolated figure centered cleanly with generous margin on a FLAT SOLID UNIFORM #FFFFFF PURE WHITE (or #000000 PURE BLACK if glowing backlit) studio backdrop. ZERO scenery, ZERO floor shadows, ZERO text, ZERO watermarks, ZERO borders.
```

### 2. 标准演员资产配置建议
- **姿态库**：全身正背影（走廊立门）、伸手触碰前景（敲门/隔墙）、抱膝蜷缩（档案缩略图）、半摘面具、手抵太阳穴（光翼爆裂）、双手捧胸（悬浮核心道具）、强广角伸手（大字镂空底图）、失重浮空跃起。
- **同构图双表情差分**：严格保持轮廓、发丝与服装一致，仅改变五官神情（如 A 咬唇隐忍 / B 灿烂大笑），供扫描线一刀切脸切换情绪。
- **核心象征道具**：1–2 件独立高反差道具（晶体心、面具、权杖等）。

### 3. 批量去底、差分提取与联络表（闸门 2）
```powershell
py -3 -X utf8 "<SKILL_DIR>/scripts/prep_assets.py" --input "<project>/raw_assets" --output "<project>/assets" --all --bg auto --tolerance 26
```
- `--all` 自动输出：透明正片 `assets/<name>.png`、工程蓝图线稿 `blueprint/<name>_bp.png`、高反差剪影 `silhouette/<name>_sil.png` 与棋盘格联络表 `contact_sheet.png`。
- **闸门 2 自检**：核对无乱码文字/边框、无发丝白边、内部白衣未被误抠穿、双表情差分对齐无跳变，确认合格后展示 `contact_sheet.png` 等用户验收。

---

## 路径 B：通用换人 / 单图模板 PV（运行时融景制片）

当用户需要“放入任意 1 张人物图都能跑满全片”的通用模板时，**不为示例角色额外 AI 批量生图**，重点把运行时 `characterKit` 与环境融合做到商业级，避免“一张贴纸来回居中贴底”：

### 1. 自动去底与多态派生（每张输入图至少派生 6 态）
- 支持纯色底四边洪泛抠图与边缘羽化去溢色；遇到复杂实景未抠底图时降级为几何裁切取景框，防止出现纯色大砖块。
- 自动在离屏画布生成：**透明正片**、**青/黑工程蓝图线稿**、**纯黑/猩红高反差剪影**、**粗网点版画**、**三阶黑红高对比版画**与**轻微色散分色层**。

### 2. 环境融景光影规范（根治“浮在背景上的纸片感”）
- **受光叠色与内光裹边（Light Wrap）**：根据当前镜头极性（寒夜冰青 / 剧场猩红 / 白纸深炭），给人物叠加低透明度环境主色叠层与边缘内发光（Rim Tint），让角色真正处在舞台灯光内，而不是原封不动贴在背景上。
- **多景别与非对称裁切**：利用智能头部焦段锁定（跳过猫耳/呆毛/头顶装饰），在代码里实现**眼部极窄条、左上偏置特写、斜切半脸、底部锚定全景**等机位差异；仅允许半身平切图贴底，全身立绘可配合阴影落地或空间悬浮。
- **四极性轮廓分离**：白纸底自动为浅发角色描极细炭黑印刷边，纯黑场自动为深衣角色加克制冷青/猩红逆光轮廓线。

### 3. 通用模板压测节制线（避免过度工程耗尽预算）
- 兼容性验证仅需覆盖 **3 个代表边界样例**（如：标准透明全身立绘、底边平切半身像、复杂背景未去底 JPG）即可，严禁用大量开发轮次自绘“火柴人压力测试集”去挤占正文镜头的视觉精雕预算。
