import {createControls} from '../components/web/controls.js';
import {inputField, otpInput} from '../components/web/inputs.js';
import {dynamicIcon} from '../components/web/dynamic-icon.js';
import {menu, combobox, toggleSwitch, choiceGroup, dialog, tooltip, toast, progress, popover, tableSort, searchField, passwordField, numberField, steps, upload, tagInput, selectMenu, sidenav} from '../components/web/collections.js';

const $ = id => document.getElementById(id), root = new URL('../', import.meta.url), html = document.documentElement;
let manifest, data, controls, tabs, reduce = matchMedia('(prefers-reduced-motion: reduce)').matches, failed = false;
const state = {mode: 'light', enlarged: false, menu: null, combo: null, choice: null, tab: 0, step: 1, status: 'all', tags: ['翻唱', '新歌']};

const manifestData = await (await fetch(new URL('generated/manifest.json', root), {cache: 'no-store'})).json();
const bundle = await (await fetch(new URL(manifestData.bundle + '/profiles.json', root))).json();
manifest = manifestData;
data = bundle.profiles.management.web;
await new Promise((resolve, reject) => {
  const link = $('tokens');
  link.onload = resolve;
  link.onerror = () => reject(Error('共同样式无法加载'));
  link.href = new URL(manifest.bundle + '/tokens.css', root);
});

controls = createControls(() => data.motion, () => reduce);
controls.bind(document.querySelectorAll('button'));

// 按钮出现异常时给出真实结果，不用点击本身冒充成功。
$('busy-action').addEventListener('click', async () => {
  const result = $('busy-result'), willFail = failed;
  result.textContent = '处理中…';
  try {
    await controls.button($('busy-action')).run(signal => new Promise((resolve, reject) => {
      const timer = setTimeout(() => (willFail ? reject(Error('本地模拟失败，可重试')) : resolve()), 650);
      signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, {once: true});
    }));
    result.textContent = willFail ? '本地模拟失败，可重试' : '本地操作完成';
  } catch (error) {
    result.textContent = error.message;
  }
});

// 图标：心形按钮的持续状态；提醒沿用公共动态图标。
$('icon-liked').addEventListener('click', () => {
  const on = $('icon-liked').getAttribute('aria-pressed') !== 'true';
  $('icon-liked').setAttribute('aria-pressed', String(on));
});
dynamicIcon($('bell-icon'), {kind: 'bell', getMotion: () => data.motion, getReduced: () => reduce});

tabs = controls.tabs({
  buttons: [0, 1, 2].map(i => $('tab-' + i)),
  indicator: document.querySelector('.plate'),
  panels: [0, 1, 2].map(i => $('panel-' + i)),
  onChange: index => state.tab = index
});

menu({
  trigger: $('menu-trigger'), list: $('menu-list'), controls,
  onSelect: item => { state.menu = item.dataset.value; $('menu-result').textContent = '已选择：' + item.textContent.trim(); },
  onOpenChange: open => $('menu-trigger').setAttribute('aria-pressed', String(open))
});

const statusSelect = selectMenu({
  root: $('status-select'), list: $('status-select-list'),
  onSelect: (value, item) => {
    state.status = value;
    $('select-result').textContent = '当前：' + item.textContent.trim();
  }
});

choiceGroup({element: $('choice-group'), onChange: (item, value) => { state.choice = value; $('choice-result').textContent = '当前角色：' + item.textContent.trim(); }});

toggleSwitch({element: $('switch-remind'), onChange: value => { $('switch-result').textContent = '开播前提醒' + (value ? '已开启' : '已关闭'); }});
toggleSwitch({element: $('switch-quiet'), onChange: value => { $('switch-result').textContent = '免打扰' + (value ? '已开启' : '已关闭'); }});
// 勾选与开关同一种按钮形态；勾选读 pressed 状态，不画对勾。
for (const check of document.querySelectorAll('.hj-check')) {
  toggleSwitch({element: check, role: null, state: 'aria-pressed', onChange: () => {}});
}

const noteField = inputField($('field-note'), {message: $('field-note-message')});
$('field-check').addEventListener('click', () => {
  if (!noteField.composing && !$('field-note').value.trim()) { noteField.setStatus('error', '请先写一条备注。'); $('field-note').focus(); }
  else noteField.setStatus('success', '可以保存。');
});
$('field-outline').addEventListener('input', () => {
  const length = [...$('field-outline').value].length;
  $('field-outline-count').textContent = length + ' / 200';
});

combobox({input: $('combo-input'), list: $('combo-list'), emptyText: '没有匹配的主播',
  onSelect: (value, item) => { state.combo = value; $('combo-result').textContent = '已选择：' + item.textContent.trim(); }});

const otp = otpInput($('otp'), {message: $('otp-message'), getMotion: () => data.motion, getReduced: () => reduce});
$('otp-verify').addEventListener('click', async () => {
  if (!otp.complete) { otp.setStatus('error', '请补齐六位验证码。'); otp.focus(otp.slots.findIndex(value => !value)); return; }
  const value = otp.value;
  await controls.button($('otp-verify')).run(async signal => {
    otp.setStatus('pending', '正在本地模拟验证…');
    await new Promise(resolve => setTimeout(resolve, 650));
    if (signal.aborted) return;
    const ok = !failed && value === '123456';
    otp.setStatus(ok ? 'success' : 'error', ok ? '本地模拟验证通过。' : failed ? '本地模拟请求失败，验证码已保留。' : '验证码不匹配，请更正后重试。');
  });
});
$('otp-clear').addEventListener('click', () => { otp.clear(); otp.focus(0); });

$('slider-zoom').addEventListener('input', () => { $('slider-zoom-value').textContent = $('slider-zoom').value + '%'; });

const dialogApi = dialog({element: $('dialog')});
$('open-dialog').addEventListener('click', () => dialogApi.open($('open-dialog')));
$('dialog-close').addEventListener('click', () => dialogApi.close());
$('dialog-cancel').addEventListener('click', () => dialogApi.close());
$('dialog-confirm').addEventListener('click', () => {
  dialogApi.close();
  toast({stack: $('toast-stack'), message: '本地演示：已删除（未连接服务）。', tone: 'neutral', seconds: 4});
});

tooltip({owner: $('show-tooltip'), content: '提示只补充说明，不作为唯一信息来源。'});
$('show-tooltip').addEventListener('click', () => toast({stack: $('toast-stack'), message: '提示出现在按钮上方。', seconds: 3}));
$('push-toast').addEventListener('click', () => toast({stack: $('toast-stack'), message: failed ? '本地模拟保存失败，可直接重试。' : '已保存到当前窗口。', tone: failed ? 'error' : 'success', seconds: 4}));

progress({element: $('progress-known'), value: 42, label: '已知进度'});
progress({element: $('progress-unknown'), value: null, label: '未知进度'});

// ——— 数据与结构 ———
const sortLabels = {name: '场次', time: '时间', status: '状态', duration: '时长'};
const tableApi = tableSort({table: $('session-table'), onSort: (key, direction) => {
  $('sort-result').textContent = '已按' + sortLabels[key] + (direction === 'ascending' ? '升序' : '降序') + '排列（本地演示）。';
}});
const stepApi = steps({element: $('steps'), index: 1, onChange: at => { state.step = at; }});
$('steps-next').addEventListener('click', () => stepApi.set(Math.min(2, stepApi.index + 1)));
$('steps-reset').addEventListener('click', () => stepApi.set(0));

// 手风琴区域此刻仍在 hidden 分组里，量不到内容高度；先建好，等分组可见后再同步一次。
const accordions = [];
for (const accordion of document.querySelectorAll('.hj-accordion')) {
  for (const trigger of accordion.querySelectorAll('.hj-accordion-trigger')) {
    const region = trigger.nextElementSibling;
    // 手风琴复用公共 disclosure，展开高度与减弱动态行为保持一致。
    accordions.push(controls.disclosure({trigger, region, arrow: trigger.querySelector('svg'), open: trigger.getAttribute('aria-expanded') === 'true'}));
  }
}

// ——— 浮层与流程 ———
const popoverApi = popover({trigger: $('popover-trigger'), panel: $('popover')});
const minutesApi = numberField({input: $('popover-minutes'), step: 5, min: 0, max: 60});
$('popover-save').addEventListener('click', () => {
  $('overlay-result').textContent = '提醒已改为开播前 ' + minutesApi.value + ' 分钟（本地演示）。';
  popoverApi.close();
});
$('popover-cancel').addEventListener('click', () => { popoverApi.close(); $('popover-trigger').focus({preventScroll: true}); });

const drawerApi = dialog({element: $('drawer'), className: 'hj-drawer'});
$('open-drawer').addEventListener('click', () => drawerApi.open($('open-drawer')));
$('drawer-close').addEventListener('click', () => drawerApi.close());
$('drawer-done').addEventListener('click', () => drawerApi.close());
$('open-sheet-dialog').addEventListener('click', () => dialogApi.open($('open-sheet-dialog')));

searchField({input: $('search-input'), clear: $('search-clear'), list: $('search-list'), onInput: value => {
  $('search-result').textContent = value ? '正在筛选：' + value : '输入后实时筛选。';
}, onSelect: value => { $('search-result').textContent = '已选中场次：' + value; }});
// 密码：可见时换成划掉的眼睛，图标本身说明当前状态，不靠文字变化。
const EYE = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M2.5 12S6 6.5 12 6.5 21.5 12 21.5 12 18 17.5 12 17.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M2.5 12S6 6.5 12 6.5c1.7 0 3.2.5 4.5 1.2M21.5 12S18 17.5 12 17.5c-1.7 0-3.2-.5-4.5-1.2"/><path d="M4 4l16 16"/></svg>';
const passwordApi = passwordField({
  input: $('password-input'), toggle: $('password-toggle'),
  render: (visible, button) => { button.innerHTML = visible ? EYE_OFF : EYE; }
});
upload({drop: $('file-drop'), input: $('file-input'), list: $('file-list'), onFiles: files => {
  $('overlay-result').textContent = files.length ? '本地已选中 ' + files.length + ' 个文件（未上传）。' : '尚未调整提醒。';
}});
tagInput({element: $('tag-input'), input: $('tag-field'), tags: $('tag-input'), onChange: value => {
  state.tags = value;
  $('tag-result').textContent = value.length ? '已选：' + value.join('、') : '还没有标签。';
}});
$('link-action').addEventListener('click', () => { $('link-result').textContent = '邀请链接已复制到剪贴板（本地演示）。'; });

// 侧栏导航：选中底块连续移动；示例里只切当前项，不真的跳转。
const nav = sidenav({element: document.querySelector('.hj-sidenav')});

// 分组导航：滚到对应区块，滚动位置反映当前分组。
const groups = [...document.querySelectorAll('.group')];
$('group-links').innerHTML = groups.map(group => '<li><a href="#' + group.id + '">' + group.querySelector('h1').textContent + '</a></li>').join('');
const links = [...$('group-links').querySelectorAll('a')];
const spy = new IntersectionObserver(entries => {
  for (const entry of entries) if (entry.isIntersecting) {
    for (const link of links) link.setAttribute('aria-current', String(link.getAttribute('href') === '#' + entry.target.id));
  }
}, {rootMargin: '-20% 0px -70% 0px'});
for (const group of groups) spy.observe(group);

$('mode').addEventListener('click', () => {
  state.mode = state.mode === 'light' ? 'dark' : 'light';
  html.dataset.theme = state.mode;
  $('mode').firstElementChild.textContent = state.mode === 'dark' ? '切换浅色' : '切换深色';
  controls.settle();
  tabs.layout(false);
});
$('style').addEventListener('click', () => {
  state.enlarged = !state.enlarged;
  html.style.setProperty('--text-scale', state.enlarged ? 1.25 : 1);
  $('style').setAttribute('aria-pressed', String(state.enlarged));
  $('style').firstElementChild.textContent = state.enlarged ? '字号 100%' : '字号 125%';
  requestAnimationFrame(() => tabs.layout(false));
});
$('reduce').addEventListener('click', () => {
  reduce = !reduce;
  $('reduce').setAttribute('aria-pressed', String(reduce));
  controls.settle();
});
$('simulate-failure').addEventListener('click', () => {
  failed = !failed;
  $('simulate-failure').setAttribute('aria-pressed', String(failed));
});

$('source-status').textContent = 'Web · ' + manifest.build_id.slice(0, 8);
$('build-stamp').textContent = '构建 ' + manifest.build_id.slice(0, 8) + ' · 本地演示';
$('groups').hidden = false;
// 分组可见后才有真实高度：展开项量出内容高度，收起项显式归零并置为 inert。
for (const reveal of accordions) reveal.setOpen(reveal.open, false);
nav.layout(false);
document.documentElement.dataset.ready = 'true';

// 供验证脚本读取的最小状态，不参与交互。
window.componentLibrary = {
  getState: () => ({
    build_id: manifest.build_id,
    mode: state.mode,
    enlarged: state.enlarged,
    reduce,
    failed,
    tab: state.tab,
    menu: state.menu,
    combo: state.combo,
    choice: state.choice,
    otp: otp.value,
    step: state.step,
    tags: state.tags,
    sort: tableApi.state,
    search: $('search-input').value,
    password_visible: $('password-input').type === 'text',
    popover_open: popoverApi.open,
    drawer_open: $('drawer').open,
    files: [...$('file-list').querySelectorAll('.hj-file-name')].map(node => node.textContent),
    dialog_open: $('dialog').open,
    toasts: $('toast-stack').children.length,
    known_progress: $('progress-known').getAttribute('aria-valuenow'),
    unknown_progress: $('progress-unknown').dataset.indeterminate
  })
};

window.addEventListener('pagehide', event => {
  if (event.persisted) return;
  otp.dispose();
  controls.dispose();
  spy.disconnect();
});
