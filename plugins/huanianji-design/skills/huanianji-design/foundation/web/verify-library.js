// 组件库自检：只读页面实际计算值与 ARIA 状态。
// 与 verify.js / verify-alignment.js 同一约定，函数体可直接在页面上下文求值。
// Esc、焦点这类浏览器原生行为必须由真实按键验证，因此本脚本只断言「状态」，
// 键盘路径由 playwright-cli 的 press 单独复跑；每项检查前先把浮层复位到关闭态。
async () => {
  const {tagInput} = await import(new URL('../components/web/collections.js', location.href));
  const $ = id => document.getElementById(id), wait = ms => new Promise(r => setTimeout(r, ms));
  const checks = [], check = (name, passed, detail = null) => checks.push({name, passed, detail});
  const rect = element => element.getBoundingClientRect();
  const visible = element => getComputedStyle(element).display !== 'none';
  // 关闭动画结束后才真正 display:none，复位要等它走完。
  async function resetOverlays() {
    for (const id of ['dialog', 'drawer']) if ($(id).open) { $(id).close(); }
    if (visible($('popover'))) $('popover-trigger').click();
    await wait(360);
  }

  for (let i = 0; i < 50 && !window.componentLibrary; i++) await wait(100);
  await document.fonts.ready;
  const state = () => window.componentLibrary.getState();
  await resetOverlays();

  check('manifest_loaded', !!state().build_id, state().build_id);
  check('all_groups_rendered', document.querySelectorAll('.group').length === 7, document.querySelectorAll('.group').length);
  check('group_nav_matches_groups',
    [...document.querySelectorAll('#group-links a')].length === document.querySelectorAll('.group').length);

  // 关闭的浮层不能参与布局：作者样式一旦写 display，页面会被撑宽。
  check('closed_overlays_do_not_inflate_page',
    document.documentElement.scrollWidth <= document.documentElement.clientWidth
    && !visible($('dialog')) && !visible($('drawer')),
    {scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth});

  // 下拉菜单：ARIA 关系成立，打开后焦点进入菜单。
  $('menu-trigger').click(); await wait(40);
  const menuItems = [...$('menu-list').querySelectorAll('.hj-menu-item')];
  check('menu_opens_as_menu',
    $('menu-trigger').getAttribute('aria-expanded') === 'true'
    && $('menu-list').getAttribute('role') === 'menu'
    && menuItems.every(item => item.getAttribute('role') === 'menuitem')
    && $('menu-list').contains(document.activeElement));
  // 用触发器重新收起，避免依赖合成键盘事件。
  $('menu-trigger').click(); await wait(40);
  check('menu_closed_state',
    $('menu-trigger').getAttribute('aria-expanded') === 'false' && $('menu-list').hidden);

  // 按钮不随网格拉满整行：视觉宽度应明显小于所在行。
  const sampleButton = document.querySelector('#group-actions .row > button');
  check('buttons_keep_content_width',
    rect(sampleButton).width < rect(sampleButton.parentElement).width * 0.6,
    {button: Math.round(rect(sampleButton).width), row: Math.round(rect(sampleButton.parentElement).width)});

  // 表格排序：aria-sort 属于列头，且一次只有一列带排序状态。
  document.querySelector('th[data-sort="status"] .hj-table-sort').click(); await wait(40);
  const sorted = [...document.querySelectorAll('#session-table th[aria-sort]')];
  check('table_sort_on_header_only',
    sorted.length === 1 && sorted[0].dataset.sort === 'status' && sorted[0].getAttribute('aria-sort') === 'ascending'
    && document.querySelectorAll('#session-table button[aria-sort]').length === 0);
  check('table_selection_uses_data_attribute',
    !!$('session-table').querySelector('tbody tr[data-selected="true"]')
    && !$('session-table').querySelector('[aria-selected]'));

  // 步骤条：当前步骤用 aria-current，完成态不占用该属性。
  const steps = [...document.querySelectorAll('.hj-step')];
  check('steps_mark_current_once',
    steps.filter(step => step.getAttribute('aria-current') === 'step').length === 1
    && steps.filter(step => step.dataset.state === 'done').length === 1
    && steps.every(step => !step.hasAttribute('aria-label')));

  // 搜索框与密码框须撑满所在列，否则清空/显示按钮会落到输入框外。
  check('search_and_password_fill_column',
    Math.abs(rect($('search-input')).width - rect($('search-input').parentElement).width) < 2
    && Math.abs(rect($('password-input')).width - rect($('password-input').parentElement).width) < 2,
    {search: Math.round(rect($('search-input')).width), password: Math.round(rect($('password-input')).width)});

  // 密码切换只改可见性，不动值。
  const secret = $('password-input').value;
  $('password-toggle').click(); await wait(20);
  const revealed = $('password-input').type === 'text' && $('password-input').value === secret
    && $('password-toggle').getAttribute('aria-pressed') === 'true';
  $('password-toggle').click(); await wait(20);
  check('password_toggle_keeps_value', revealed);

  // 手风琴：收起项高度为零且 inert，展开项有真实高度。
  const regions = [...document.querySelectorAll('.hj-accordion-region')];
  check('accordion_states_match_aria',
    regions[0].getBoundingClientRect().height > 10 && !regions[0].inert
    && regions[1].getBoundingClientRect().height === 0 && regions[1].inert,
    regions.map(region => Math.round(region.getBoundingClientRect().height)));

  // 气泡：显示时才占位，并声明 aria-expanded。
  $('popover-trigger').click(); await wait(40);
  const popoverOpen = visible($('popover')) && $('popover-trigger').getAttribute('aria-expanded') === 'true'
    && rect($('popover')).right <= document.documentElement.clientWidth;
  $('popover-trigger').click(); await wait(40);
  check('popover_toggles_in_place', popoverOpen && !visible($('popover'))
    && $('popover-trigger').getAttribute('aria-expanded') === 'false');

  // 抽屉：打开时贴住视口右缘并接管焦点，关闭后回到不可见。
  // 有滚动条时铺满的是 scrollWidth 一侧，不是 clientWidth，避免断言差一个滚动条宽度。
  // 真实点击会先把焦点落到按钮上，脚本里的 .click() 不会，因此显式前置焦点。
  // 位置要在入场过渡结束后取，滑动中的 rect 还停在视口外。
  $('open-drawer').focus(); $('open-drawer').click(); await wait(420);
  const drawerOpen = $('drawer').open && visible($('drawer')) && $('drawer').contains(document.activeElement)
    && Math.abs(rect($('drawer')).right - document.documentElement.clientWidth) < 20;
  $('drawer-done').click(); await wait(420);
  check('drawer_opens_and_returns_focus',
    drawerOpen && !$('drawer').open && !visible($('drawer')) && document.activeElement === $('open-drawer'));

  // 对话框：同一套行为，关闭后也要回到不可见。
  $('open-sheet-dialog').focus(); $('open-sheet-dialog').click(); await wait(120);
  const dialogOpen = $('dialog').open && visible($('dialog'));
  $('dialog-cancel').click(); await wait(420);
  check('dialog_closes_back_to_hidden',
    dialogOpen && !$('dialog').open && !visible($('dialog')) && document.activeElement === $('open-sheet-dialog'));

  // 标签输入：页面里写死的初始标签也要能移除。
  // 自检不能改样例本身，因此在隔离容器里建一份等价结构再验证。
  const probeHost = document.createElement('div');
  probeHost.innerHTML = '<div class="hj-tag-input">'
    + '<span class="hj-tag" data-value="甲">甲<button class="hj-tag-close" aria-label="移除 甲">×</button></span>'
    + '<span class="hj-tag" data-value="乙">乙<button class="hj-tag-close" aria-label="移除 乙">×</button></span>'
    + '<input type="text" aria-label="添加标签"></div>';
  probeHost.style.cssText = 'position:fixed;left:-9999px;top:0';
  document.body.append(probeHost);
  const probeText = [];
  const probe = tagInput({element: probeHost.firstElementChild,
    input: probeHost.querySelector('input'), tags: probeHost.firstElementChild,
    onChange: value => probeText.push(value.length)});
  probeHost.querySelector('.hj-tag .hj-tag-close').click(); await wait(20);
  check('tag_input_removes_initial_tags', probe.value.join() === '乙', probe.value);
  probe.dispose();
  probeHost.remove();

  // 上传区可键盘到达，且只报告本地选中。
  check('upload_zone_is_reachable',
    $('file-drop').tabIndex === 0 && $('file-drop').getAttribute('role') === 'button');

  // 下拉选择：与下拉菜单同一套浮层，语义走 listbox，触发器显示所选值。
  $('status-select').querySelector('.hj-select-toggle').click(); await wait(60);
  const selectList = $('status-select-list');
  const selectOverlay = selectList.getAttribute('role') === 'listbox'
    && !selectList.hidden && getComputedStyle(selectList).position === 'absolute'
    && $('status-select').querySelector('.hj-select-toggle').getAttribute('aria-expanded') === 'true'
    && Math.abs(rect(selectList).left - rect($('status-select')).left) < 2;
  await wait(260);
  const liveItem = [...selectList.querySelectorAll('.hj-menu-item')].find(item => item.dataset.value === 'live');
  liveItem.click(); await wait(320);
  check('select_uses_menu_overlay',
    selectOverlay
    && $('status-select').querySelector('.hj-select-value').textContent.trim() === '直播中'
    && $('select-result').textContent.trim() === '当前：直播中'
    && $('status-select').getAttribute('data-open') === 'false'
    && [...selectList.querySelectorAll('.hj-menu-item')].filter(item => item.getAttribute('aria-selected') === 'true').length === 1,
    {overlay: selectOverlay, value: $('status-select').querySelector('.hj-select-value').textContent.trim()});

  // 组合框：候选是输入框下缘的浮层，不占布局；筛选与收起各走一条路径。
  $('combo-input').focus(); await wait(260);
  const comboBox = rect($('combo-list')), comboInput = rect($('combo-input'));
  const comboOverlay = getComputedStyle($('combo-list')).position === 'absolute'
    && !$('combo-list').hidden
    && Math.abs(comboBox.left - comboInput.left) < 2
    && Math.abs(comboBox.width - comboInput.width) < 2
    && comboBox.top >= comboInput.bottom;
  $('combo-input').value = '林';
  $('combo-input').dispatchEvent(new Event('input', {bubbles: true}));
  await wait(60);
  const comboFiltered = [...$('combo-list').querySelectorAll('.hj-menu-item')].filter(item => !item.hidden).map(item => item.textContent.trim());
  $('combo-input').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  await wait(300);
  check('combobox_list_floats_under_input',
    comboOverlay && comboFiltered.join() === '林溪' && $('combo-list').hidden
    && $('combo-input').getAttribute('aria-expanded') === 'false',
    {overlay: comboOverlay, filtered: comboFiltered});
  $('combo-input').value = '';
  $('combo-input').dispatchEvent(new Event('input', {bubbles: true}));
  await wait(40);
  $('combo-input').blur();

  // 搜索：同一套浮层；没有结果时用一行说明代替空面板。
  $('search-input').focus(); await wait(260);
  const searchBox = rect($('search-list')), searchInput = rect($('search-input'));
  const searchOverlay = getComputedStyle($('search-list')).position === 'absolute'
    && Math.abs(searchBox.left - searchInput.left) < 2
    && Math.abs(searchBox.width - searchInput.width) < 2
    && searchBox.top >= searchInput.bottom;
  $('search-input').value = 'zzz';
  $('search-input').dispatchEvent(new Event('input', {bubbles: true}));
  await wait(60);
  const emptyState = $('search-list').dataset.empty === 'true'
    && [...$('search-list').querySelectorAll('.hj-menu-item')].every(item => item.hidden);
  // 清空后仍有候选可点，列表保持打开；关闭由 Esc 或点外部承担。
  $('search-clear').click(); await wait(120);
  const clearedStillListed = $('search-input').value === ''
    && $('search-list').dataset.empty === 'false'
    && [...$('search-list').querySelectorAll('.hj-menu-item')].every(item => !item.hidden);
  $('search-input').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  await wait(320);
  check('search_list_floats_and_reports_empty',
    searchOverlay && emptyState && clearedStillListed && $('search-list').hidden,
    {overlay: searchOverlay, empty: emptyState, cleared: clearedStillListed});

  // 搜索框只留一个清空入口：原生 search 的取消按钮必须在样式层被关掉。
  const hidesNativeCancel = [...document.styleSheets].some(sheet => {
    try { return [...sheet.cssRules].some(rule => (rule.selectorText || '').includes('::-webkit-search-cancel-button')); }
    catch { return false; }
  });
  check('search_has_single_clear_button',
    hidesNativeCancel && document.querySelectorAll('.hj-search-clear').length === 1
    && $('search-input').getAttribute('type') === 'search');

  // 开关与勾选共用按钮形态：没有滑动轨道，持续状态只靠底色与 ARIA。
  const switchNode = $('switch-remind');
  const offColor = getComputedStyle(switchNode).backgroundColor;
  $('switch-remind').click(); await wait(280);
  const switchOn = switchNode.getAttribute('aria-checked') === 'true'
    && switchNode.getAttribute('role') === 'switch'
    && switchNode.children.length === 0
    && getComputedStyle(switchNode).backgroundColor !== offColor;
  const onColor = getComputedStyle(switchNode).backgroundColor;
  $('switch-remind').click(); await wait(280);
  check('switch_is_button_not_track',
    switchOn && switchNode.getAttribute('aria-checked') === 'false'
    && switchNode.children.length === 0
    && getComputedStyle(switchNode).backgroundColor !== onColor,
    {on: onColor, off: offColor});

  // 单选组：没有原生圆点，选中态靠底纹而非描边圆环。
  const choices = [...document.querySelectorAll('.hj-choice')];
  const groupColor = getComputedStyle($('choice-group')).backgroundColor;
  choices[2].click(); await wait(280);
  const chosenColor = getComputedStyle(choices[2]).backgroundColor;
  const otherColor = getComputedStyle(choices[0]).backgroundColor;
  check('choice_group_has_no_radio_dot',
    choices.every(choice => !choice.querySelector('input') && !choice.querySelector('[role="radio"]'))
    && choices.filter(choice => choice.getAttribute('aria-checked') === 'true').length === 1
    && choices[2].getAttribute('aria-checked') === 'true'
    && chosenColor !== otherColor && chosenColor !== groupColor,
    {chosen: chosenColor, other: otherColor, group: groupColor});

  // 侧栏导航：选中底块与当前项重合，点另一项后底块跟随移动。
  const navLinks = [...document.querySelectorAll('.hj-sidenav-link')];
  const plate = document.querySelector('.hj-sidenav-plate');
  const plateBefore = rect(plate);
  const currentBefore = navLinks.findIndex(link => link.getAttribute('aria-current') === 'page');
  navLinks[2].click(); await wait(320);
  const plateAfter = rect(plate);
  check('sidenav_plate_follows_current',
    !!plate && currentBefore >= 0
    && Math.abs(plateBefore.top - rect(navLinks[currentBefore]).top) < 2
    && navLinks[2].getAttribute('aria-current') === 'page'
    && navLinks.filter(link => link.getAttribute('aria-current') === 'page').length === 1
    && Math.abs(plateAfter.top - rect(navLinks[2]).top) < 2
    && Math.abs(plateAfter.left - rect(navLinks[2]).left) < 2,
    {before: Math.round(plateBefore.top), after: Math.round(plateAfter.top)});

  // 标签输入：输入框在前，已有标签在后并带可见底框。
  const tagInputNode = document.querySelector('.hj-tag-input');
  const tagNodes = [...tagInputNode.querySelectorAll('.hj-tag')];
  const tagSurface = tagNodes.length ? getComputedStyle(tagNodes[0]) : null;
  check('tags_follow_input_with_surface',
    tagNodes.length > 0
    && rect(tagNodes[0]).left > rect(tagInputNode.querySelector('input')).right - 1
    && tagSurface.backgroundColor !== 'rgba(0, 0, 0, 0)'
    && tagSurface.borderTopWidth !== '0px',
    {tags: tagNodes.map(tag => tag.textContent.trim()), lefts: tagNodes.map(tag => Math.round(rect(tag).left))});

  // 密码：显示/隐藏切换只换图标，行高不动，也不出现文字标签。
  const passwordToggle = $('password-toggle');
  const rowBefore = Math.round(rect($('password-input')).height);
  passwordToggle.click(); await wait(80);
  const rowAfter = Math.round(rect($('password-input')).height);
  const hasIcon = passwordToggle.querySelector('svg') !== null;
  const iconOnly = passwordToggle.textContent.trim() === '';
  passwordToggle.click(); await wait(80);
  check('password_toggle_is_icon_and_stable',
    rowBefore === rowAfter && hasIcon && iconOnly,
    {before: rowBefore, after: rowAfter, icon: hasIcon, text: passwordToggle.textContent.trim()});

  // 分割按钮：两段等高，箭头段不靠内容撑高；两段外角要闭合，中间相接的两角为零。
  const splitNodes = [...document.querySelectorAll('.hj-split-button > button')];
  const splitParts = splitNodes.map(button => Math.round(rect(button).height));
  const corners = splitNodes.map(button => {
    const cs = getComputedStyle(button);
    return [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomRightRadius, cs.borderBottomLeftRadius].map(v => Math.round(parseFloat(v)));
  });
  // 右段只有图标、宽度约为左段一半，右上角按窄段单独收窄，不与左段共用同一档。
  const familyTopRight = Math.round(parseFloat(
    getComputedStyle(document.documentElement).getPropertyValue('--hj-radius-button').trim().split(/\s+/)[1]));
  const endsClosed = corners.length === 2
    && corners[0][0] > 0 && corners[0][3] > 0 && corners[0][1] === 0 && corners[0][2] === 0
    && corners[1][1] > 0 && corners[1][2] > 0 && corners[1][0] === 0 && corners[1][3] === 0
    // 与完整家族圆角的右上角比较：左段右上角为 0，不能拿来当基准。
    && corners[1][1] < familyTopRight;
  check('split_button_segments_align',
    splitParts.length === 2 && splitParts[0] === splitParts[1] && endsClosed, {heights: splitParts, corners});

  // 圆角分档：同一套家族轮廓按控件高度缩一档，不能让 20px 角落在 40px 高的小控件上。
  // 20px 正好是 40px 高度的一半，直接套用会把角吃成四分之一圆。
  {
    const radius = (selector, prop) => {
      const node = document.querySelector(selector);
      return node ? Math.round(parseFloat(getComputedStyle(node)[prop])) : null;
    };
    const rows = [
      ['48px', radius('button.primary', 'borderTopRightRadius'), radius('button.primary', 'borderTopLeftRadius')],
      ['40px', radius('.hj-switch', 'borderTopRightRadius'), radius('.hj-switch', 'borderTopLeftRadius')],
      ['32px', radius('.hj-page', 'borderTopRightRadius'), radius('.hj-page', 'borderTopLeftRadius')],
    ].filter(row => row[1] !== null);
    const ordered = rows.every((row, i) => i === 0 || row[1] < rows[i - 1][1]);
    // 每一档的右上角都必须明显小于自身高度的一半，否则角会被吃成四分之一圆。
    const safe = rows.every(row => row[1] > row[2] && row[1] < parseInt(row[0], 10) / 2);
    check('button_radius_scales_with_height', ordered && safe, rows);
  }

  // 放大字号并减少动态后，布局仍不溢出。
  $('style').click(); $('reduce').click(); await wait(240);
  check('enlarged_text_stays_in_viewport',
    document.documentElement.scrollWidth <= document.documentElement.clientWidth,
    {scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth});
  $('style').click(); $('reduce').click(); await wait(160);

  return {url: location.href, build_id: state().build_id, checks,
    failed: checks.filter(item => !item.passed), state: state()};
}
