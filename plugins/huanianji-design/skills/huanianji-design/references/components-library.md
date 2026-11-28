# 组件库：菜单、数据展示与浮层

2026-11-28。本批补齐此前缺失的常规组件族，范围是 Web 公共实现与可运行样张；Godot 端尚未实现对应组件。所有外观仍只读生成的 `--hj-*` 角色，不在此写死颜色、字号或间距。实际入口是 [library.html](../foundation/web/library.html)，一次显示全部七个分组。

## 为什么加这一批

此前公共层只有按钮、Tab、局部展开、普通输入、验证码与三个动态图标。真实产品要用的下拉菜单、表格、对话框、通知、抽屉等都没有，每次都得现场手写，于是间距、字号、状态外观各写一套，这正是反复返工的来源。本批把它们收敛成一套可复用的公共实现，并给出可核对的样张。

## 分层

| 文件 | 职责 |
|---|---|
| [collections.css](../foundation/components/web/collections.css) | 外观。只看 `--hj-*` 角色；焦点、层叠、浮层阴影、减少动态集中在此 |
| [collections.js](../foundation/components/web/collections.js) | 行为。状态、键盘、ARIA 关系；不含文案与业务结果 |
| [library.html](../foundation/web/library.html) / [library.js](../foundation/web/library.js) | 样张。按操作、选择、输入、展示、数据与结构、浮层与流程、反馈七组排列 |
| [verify-library.js](../foundation/web/verify-library.js) | 自检。只读计算值与 ARIA 状态，30 项 |

新增数值仍只维护在 [base.json](../foundation/tokens/base.json)：`space.control_height_small`、`elevation.overlay`、`focus.width/offset`、`layer.raised/sticky/overlay/toast` 与 `motion.overlay/tooltip/toast/progress`。产品按现有覆盖机制调整，重跑 build 后两端读取；`layer` 与 `focus` 不开放产品覆盖，因为它们决定可达性与层叠顺序。

## 组件清单

| 组件 | Web 入口 | 状态与语义 | 备注 |
|---|---|---|---|
| 下拉菜单 | `menu()` | `role=menu` / `menuitem`，`aria-expanded`、`aria-controls` | 方向键、Home/End 移动；Escape 与外部点击关闭并归还焦点；窗口缩放关闭 |
| 组合框 | `combobox()` | `role=combobox`、`aria-activedescendant`、`listbox/option` | 候选是输入框下缘的浮层，与下拉菜单同一套拉出/收回；宽度对齐输入框；点击选项不抢焦点 |
| 开关 | `toggleSwitch()` | `role=switch` + `aria-checked` | 按钮形态，点击换底色，不拨动滑块（共同规则 §3.9） |
| 单选组 | `choiceGroup()` | `radiogroup` / `radio`，单一 Tab 入口 | Tab 式底纹，不画圆点；方向键移动即选中 |
| 下拉选择 | `selectMenu()` + `.hj-select` | `aria-haspopup=listbox`、`aria-activedescendant` | 与下拉菜单同一套浮层；焦点留在触发器，展开时长出第二处焦点环即表示实现错了 |
| 表格 | `.hj-table` + `tableSort()` | `aria-sort` 只写在列头 | 行选中用 `data-selected`，普通 table 不支持 `aria-selected` |
| 描述列表 | `.hj-desc` | `dl` + `div` 包裹键值对 | 标签列对齐 |
| 步骤条 | `.hj-steps` + `steps()` | 当前项 `aria-current="step"`，已完成 `data-state="done"` | 不另写 `aria-label`，避免覆盖可见文字 |
| 侧栏导航 | `.hj-sidenav` + `sidenav()` | 链接或按钮，`aria-current="page"` | 选中底块用位移与尺寸过渡在项之间移动，不整块淡入淡出 |
| 工具条 | `.hj-toolbar` | `role=toolbar` 由调用方给 | 中间用 `.hj-toolbar-spacer` 推开 |
| 手风琴 | `.hj-accordion` + `controls.disclosure` | `aria-expanded` / `aria-controls` | 复用公共展开，高度与箭头同一运动 |
| 气泡 | `popover()` | `aria-expanded`、`aria-controls` | 点击开关，内容可交互；Esc 与失焦关闭 |
| 对话框 | `dialog()` | 原生 `<dialog>` + `showModal()` | 焦点边界、Esc、顶层与遮罩由浏览器提供 |
| 抽屉 | `dialog({className:'hj-drawer'})` | 同上 | 换外观类名，不再写一份焦点管理 |
| 提示 | `tooltip()` | `aria-describedby` | 只补充说明，不承载唯一信息 |
| 通知条 | `toast()` | `role=status`，错误用 `role=alert` | 自动消失只在明确传秒数时启用 |
| 进度 | `progress()` | `role=progressbar`；未知进度移除 `aria-valuenow` | 不伪造百分比 |
| 搜索框 | `searchField()` | 原生 `type=search`；传 `list` 时按组合框语义补 `combobox` | 候选浮层与组合框同一套；清空后仍有候选则保持展开，Esc 或点外部收起 |
| 密码框 | `passwordField()` | `aria-pressed` 的显示/隐藏 | 只切换 `type`，值不动；图标由调用方 `render(visible)` 提供，内边距写全以免切类型时行高变化 |
| 数字输入 | `numberField()` | 自绘步进按钮，到边界即禁用 | 隐藏原生上下箭头，避免两个入口 |
| 上传区 | `upload()` | `role=button`、可聚焦 | 只报告本地选中文件，不上传 |
| 标签输入 | `tagInput()` | 已选标签可含移除按钮 | 输入框在前、标签在后依次排列；标签带底框；回车/逗号成词，退格删除末项 |
| 标签、徽标、状态点、加载 | `.hj-tag` / `.hj-badge` / `.hj-dot` / `.hj-spinner` | 状态点配文字 | 颜色不单独承担含义 |
| 头像与身份行 | `.hj-avatar` / `.hj-identity` | — | 文字头像；身份行用普通圆角矩形与圆，不用家族式大圆角 |
| 头像组 | `.hj-avatar-group` | — | 文字头像重叠会压掉笔画，故并排而非叠压 |
| 分割按钮 | `.hj-split-button` | 两段各自可聚焦 | 两段等高（`align-items:stretch` + `.surface` 撑满），图标段不靠文字撑高；互不共用的那两角按窄段宽度单独收窄（右上 16px） |
| 卡片、统计、分隔、列表、面包屑、分页、空状态、内联提示、骨架 | 同名 `.hj-*` | 见样张 | — |

按钮轮廓按高度分三档，同一套「右上更舒展」的家族形状：48px 用 `--hj-radius-button`（12/20），40px 的开关、勾选、单选、选择器、列表行、手风琴、Tab 用 `--hj-radius-control`（10/16），32px 的页码与侧栏链接用 `--hj-radius-compact`（8/12）。小档不能沿用 20px：半径到半高就会变成四分之一圆，把角吃掉。

## 使用方式

```js
import {createControls} from './components/web/controls.js';
import {menu, dialog, popover, tableSort, numberField} from './components/web/collections.js';

const ui = createControls(() => roles.motion, () => reduced);
menu({trigger, list, controls: ui, onSelect: item => applyMenuChoice(item.dataset.value)});
const sheet = dialog({element: dialogElement});
const drawer = dialog({element: drawerElement, className: 'hj-drawer'});
const card = popover({trigger: popoverTrigger, panel: popoverPanel});
tableSort({table: tableElement, onSort: (key, direction) => requestSortedRows(key, direction)});
numberField({input: minutesInput, step: 5, min: 0, max: 60});
// 下拉选择与输入框候选共用下拉菜单的外观，不用原生弹层
selectMenu({root: statusSelect, list: statusSelectList, onSelect: (value) => applyStatus(value)});
combobox({input: hostInput, list: hostList, onSelect: value => pickHost(value)});
searchField({input: searchInput, clear: searchClear, list: searchList, onInput: filterSessions});
// 退出所属界面时逐个 dispose()
```

表格排序、上传、搜索只把结果交给调用方，公共层不判断业务成功，也不提交请求。

## 已验证与本批边界

- 本机 Web：`verify-library.js` 30 项全部通过；`verify.js` 10 项、`verify-alignment.js` 9 项不变；`verify-fragments.js` 22 项中 21 项通过，`parameters_are_per_asset` 是改动前既有的失败，未处理。
- 键盘路径单独用真实按键复跑：菜单方向键与回车选择、下拉选择的方向键/Home/End/回车、菜单/抽屉/对话框的 Escape 关闭与焦点归还。
- 本次精修后的四条外观约定：菜单拉出与收回共用位移+缩放（起点由 `@starting-style` 给）；单选用 Tab 式底纹；开关与勾选共用一种按钮形态，只换底色不拨动；输入框候选与下拉选择都是贴着输入框下缘的浮层，宽高对齐输入框。
- 一个跨页面陷阱：样张 `app.css` 里的 `input[type="text"]` 是裸标签选择器，权重高于 `.hj-input`。它会接管任何切成 `text` 类型的密码框，连内边距一起改掉，表现就是「显示密码时行距变了」。组件内已把内边距写全，页面级样张规则也已收窄到 `.topic input[type="text"]`。
- 圆角按控件高度分档，不再全部套同一组数值：`--hj-radius-button`（12/20，48px 按钮）→ `--hj-radius-control`（10/16，40px 选择、开关、勾选、列表行、手风琴、Tab）→ `--hj-radius-compact`（8/12，32px 页码与侧栏链接）。三档都是同一「右上更舒展」的家族轮廓，只是幅度随高度收缩。原因很具体：20px 恰是 40px 高度的一半，`border-radius` 到半高就变成四分之一圆，把整个角吃掉；`verify-library.js` 的 `button_radius_scales_with_height` 会断言每一档的角都严格小于自身高度的一半。
- 分割按钮的箭头段只有图标、宽约 46px，沿用 20px 右上角会占去自身宽度四成以上，看起来比左段尖。两段各用一个四角令牌（`--hj-radius-split-start` 10/0/0/10、`--hj-radius-split-end` 0/16/10/0），相接的两角为零，`split_button_segments_align` 一并断言四角闭合。令牌键名必须用连字符：下划线会原样留在变量名里，`--hj-radius-split_start` 取不到值。
- 页面上确实是「按钮」的元素里，嵌入输入框内部的小图标入口（清空 22px、显示密码 30px、标签删除 16px）仍用对称小圆角或圆形；它们附着在另一个控件里，不是独立轮廓。
- 侧栏导航的动效没有本机可对照的 共华年 录屏或代码，按 Tab 指示块的位移+尺寸过渡实现；若产品里有具体参考，需要按实际画面再对一次。
- 浅深两套均逐屏看过截图；125% 字号与减少动态下布局不出现横向溢出。
- **未实现**：Godot 端没有对应组件；产品实际界面尚未改用本批组件。二者都不能据此宣称通过。
- 样式取舍说明：对话框与抽屉的关闭态不写 `display`，交给浏览器对 `dialog:not([open])` 的 `display:none`；入场动画由 `@starting-style` 提供起点。若给它们写 `display:grid`，关闭的浮层会继续参与布局并撑宽页面。
