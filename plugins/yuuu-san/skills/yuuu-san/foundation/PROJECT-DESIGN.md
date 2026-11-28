# 便携样张入口

源机器历史结果与适用边界见[随包摘要](../references/packaged-status.md)。本电脑结果另存目标项目档案。

## 2026-11-28 视觉收敛（本机执行）

起因：维护者反馈实际产品界面反复修改仍不满意，三张截图显示：淡紫描边按钮与紫色图标字体不成套、每屏多个等权按钮、卡片与控件处处细描边、上下间距忽远忽近、每个控件右上角鼓一块。

改动落在唯一数值源 `tokens/base.json` 与消费端：

| 项 | 改动 | 原因 |
|---|---|---|
| A 形状 | `panel` 52→44；`frame` 38→30；`button` 26→20；`small`/`micro`/`check` 改为对称圆角 | §3.5 明确小尺寸可简化。原先从 panel 一路非对称到 7px，等于把身份特征变成噪音 |
| 层级 | 浅色 page `#f2f2f3`→`#e7e7ea`，soft `#f5f5f6`→`#f2f2f5`；深色 page `#19191c`→`#121215`，paper `#252528`→`#2a2a2e` | 面与面亮度差从 1.12 / 1.15 提到 1.23 / 1.31，面板不靠描边也能分层 |
| 阴影 | 新增 `elevation.raised`（1/2/0.05）与 `elevation.float`（10/30/0.08），Web 生成 `--hj-shadow-*`，Godot 写入 `StyleBoxFlat` | 层级优先用面、留白和阴影表达，而不是加框 |
| 间距 | 新增 `space.section` 40、`space.label` 8；新增 `space.control_height` 40 | 原先缺区块和标签两档，AI 只能拿现有值凑，导致节奏乱、控件高矮不齐 |
| 主次 | `action` 由近墨藏青改为强调色家族（浅色 `#3f4fa8`，对白字 7.25:1）；新增 `danger` / `danger_ink` 角色与 `.danger` 变体 | 主操作与危险操作此前同权，用户不知道先点哪个 |
| 规则 | 新增共同规则 §3.10（页面层级、区块节奏、操作主次），并接入 `SKILL.md` 与方向方法的交付前复核 | 原先所有检查项都是"有没有坏"，没有"好不好看"，复核抓不到平庸 |

同时修正两处构建缺陷：
- 子进程输出按 UTF-8 解码，Windows 默认 GBK 会让 `build.py` 直接失败。
- manifest 的资源键统一用正斜杠；原实现产出 `assets\fonts\...`，导致字体检查台在 Windows 上崩溃。

## 本机验证

- 构建：`build.py build` 与 `check` 通过，四个 profile × 浅深共八个主题已重新生成。
- Web：`verify-fragments.js` 22 项、`verify-alignment.js` 9 项、`verify.js` 10 项、`verify-library.js` 30 项全部通过；页面无 JS 错误。
- Godot 原生：`verify_controls` 20 项、`verify_inputs` 18 项全部通过；实际画面截图确认两端消费同一份源。
- 字体验证：检查台可正常打开（修复前会崩溃）；3 项 `glyphs/boundary` 失败属预期缺字检查（`expected_missing: true`），不计入回归。

## 未解决

- ~~`parameters_are_per_asset` 既有失败~~：2026-11-28 已定位为测试取样时机问题，非实现缺陷。切换素材有 `motion.select_seconds` 0.3s 的淡入，脚本原在 250ms 处读计算样式，读到中间帧（0.398 而非 0.4），业务数据本身全对。改为等足 400ms 后断言，22 项全部通过。
- `verify_combined.gd` 在本机自定义 Godot 构建下不产出结果，未取得该项证据；Web 侧等价主流程已通过。
- 新规则 §3.10 标注为待维护者确认；本次数值改动同样待维护者在实际产品中确认后再转为共同规范。
- 图 1、图 3 所属的实际产品界面尚未按新令牌重新生成与复核。
