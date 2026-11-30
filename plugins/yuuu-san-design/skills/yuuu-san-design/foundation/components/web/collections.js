// 组件库扩展层：菜单、组合框、开关、单选组、对话框、提示、通知与进度。
// 只管状态、键盘和可达关系；样式读取生成的 --hj-* 令牌，内容与业务结果由调用方提供。
import {createControls} from './controls.js';

const openMenus = new Set();
const bound = new WeakMap();

function focusables(root) {
  return [...root.querySelectorAll('button:not(:disabled),[href],input:not(:disabled),[tabindex]:not([tabindex="-1"])')]
    .filter(element => !element.closest('[hidden],[inert]') && element.offsetParent !== null);
}

// 下拉菜单：触发器与菜单同属一个作用域。点击外部、Escape、选择后关闭。
export function menu({trigger, list, placement = 'start', controls, onSelect = () => {}, onOpenChange = () => {}}) {
  if (bound.has(trigger)) return bound.get(trigger);
  const events = new AbortController();
  let open = false, dead = false, items = [...list.querySelectorAll('.hj-menu-item')];
  controls?.button(trigger);
  list.hidden = true;
  list.dataset.placement = placement;
  if (!list.id) list.id = 'hj-menu-' + crypto.randomUUID();
  trigger.setAttribute('aria-haspopup', 'menu');
  trigger.setAttribute('aria-controls', list.id);
  trigger.setAttribute('aria-expanded', 'false');
  list.setAttribute('role', 'menu');

  function paint(index = -1) {
    items.forEach((item, i) => {
      item.setAttribute('role', 'menuitem');
      item.tabIndex = i === index ? 0 : -1;
    });
  }
  function show(next) {
    if (dead || open === next) return;
    open = next;
    list.hidden = !open;
    trigger.setAttribute('aria-expanded', String(open));
    if (open) {
      openMenus.add(api);
      paint(items.findIndex(item => !item.disabled));
      items.find(item => !item.disabled)?.focus({preventScroll: true});
    } else {
      openMenus.delete(api);
      paint(-1);
    }
    onOpenChange(open);
  }
  function close({focusTrigger = false} = {}) {
    if (!open) return;
    show(false);
    if (focusTrigger) trigger.focus({preventScroll: true});
  }
  function step(delta) {
    const enabled = items.map((item, i) => (item.disabled ? -1 : i)).filter(i => i >= 0);
    if (!enabled.length) return;
    const at = enabled.indexOf(items.indexOf(document.activeElement));
    const next = enabled[(Math.max(0, at) + delta + enabled.length) % enabled.length];
    paint(next);
    items[next].focus({preventScroll: true});
  }
  trigger.addEventListener('click', event => {
    if (trigger.disabled) return;
    event.preventDefault();
    show(!open);
  }, {signal: events.signal});
  trigger.addEventListener('keydown', event => {
    if (['ArrowDown', 'ArrowUp'].includes(event.key)) {
      event.preventDefault();
      if (!open) show(true);
      else step(event.key === 'ArrowDown' ? 1 : -1);
    }
  }, {signal: events.signal});
  list.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); close({focusTrigger: true}); }
    else if (event.key === 'ArrowDown') { event.preventDefault(); step(1); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); step(-1); }
    else if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault();
      const enabled = items.filter(item => !item.disabled);
      const target = event.key === 'Home' ? enabled[0] : enabled.at(-1);
      if (target) { paint(items.indexOf(target)); target.focus({preventScroll: true}); }
    } else if (event.key === 'Tab') close();
  }, {signal: events.signal});
  list.addEventListener('click', event => {
    const item = event.target.closest('.hj-menu-item');
    if (!item || item.disabled) return;
    close({focusTrigger: true});
    onSelect(item, items.indexOf(item));
  }, {signal: events.signal});
  // 外部点击与窗口尺寸变化都关闭浮层，避免菜单脱离触发器。
  document.addEventListener('pointerdown', event => {
    if (!open) return;
    if (!list.contains(event.target) && !trigger.contains(event.target)) close();
  }, {signal: events.signal, capture: true});
  window.addEventListener('resize', () => close(), {signal: events.signal});

  const api = {
    element: trigger, list,
    get open() { return open; },
    show: () => show(true),
    close,
    refresh() {
      items = [...list.querySelectorAll('.hj-menu-item')];
      paint(open ? items.findIndex(item => !item.disabled) : -1);
    },
    dispose() {
      dead = true;
      events.abort();
      openMenus.delete(api);
      bound.delete(trigger);
    }
  };
  paint(-1);
  bound.set(trigger, api);
  return api;
}

// 建议列表：输入框下方浮出的可筛选菜单。
// 组合框与搜索框共用这一套位置、筛选与键盘行为，只有选中后的处理不同。
function suggestList({input, list, wrap, onSelect = null, emptyText = '没有匹配项'}) {
  const events = new AbortController();
  let open = false, dead = false, active = -1;
  const host = wrap || input.parentElement;
  host.classList.add('hj-combobox');
  list.hidden = true;
  list.classList.add('hj-menu');
  list.setAttribute('role', 'listbox');
  if (!list.id) list.id = 'hj-listbox-' + crypto.randomUUID();
  if (!list.hasAttribute('aria-label')) list.setAttribute('aria-label', '候选项');
  list.dataset.emptyText = emptyText;
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-expanded', 'false');
  input.setAttribute('aria-controls', list.id);
  input.setAttribute('autocomplete', 'off');

  const options = () => [...list.querySelectorAll('.hj-menu-item')].filter(item => !item.hidden);
  // aria-selected 表示「已选中的值」，键盘指向由 aria-activedescendant 表达，
  // 两者分开，否则只是路过一项也会被读成已选中。
  function paint() {
    options().forEach((item, i) => {
      item.setAttribute('role', 'option');
      if (!item.hasAttribute('aria-selected')) item.setAttribute('aria-selected', 'false');
      item.classList.toggle('is-active', i === active);
      item.tabIndex = -1;
    });
    const current = options()[active];
    if (current) {
      if (!current.id) current.id = 'hj-option-' + crypto.randomUUID();
      input.setAttribute('aria-activedescendant', current.id);
    } else input.removeAttribute('aria-activedescendant');
  }
  // 浮层宽度对齐输入框本身，而不是外层容器：容器可能被列表或标签撑宽。
  function measure() {
    list.style.minWidth = input.getBoundingClientRect().width + 'px';
  }
  function show(next) {
    if (dead || open === next) return;
    open = next;
    if (open) measure();
    list.hidden = !open;
    input.setAttribute('aria-expanded', String(open));
    host.dataset.open = String(open);
    if (!open) { active = -1; input.removeAttribute('aria-activedescendant'); }
    paint();
  }
  function filter() {
    const query = input.value.trim().toLowerCase();
    let visible = 0;
    for (const item of list.querySelectorAll('.hj-menu-item')) {
      const match = !query || item.textContent.toLowerCase().includes(query);
      item.hidden = !match;
      if (match) visible++;
    }
    list.dataset.empty = String(visible === 0);
    active = -1;
    paint();
    return visible;
  }
  function step(delta) {
    const candidates = options();
    if (!candidates.length) return;
    active = active < 0
      ? (delta > 0 ? 0 : candidates.length - 1)
      : (active + delta + candidates.length) % candidates.length;
    paint();
    options()[active]?.scrollIntoView({block: 'nearest'});
  }
  function choose(item) {
    if (!item || item.hidden) return;
    const value = item.dataset.value ?? item.textContent.trim();
    if (onSelect) {
      show(false);
      onSelect(value, item);
    } else {
      // 搜索没有选中语义：把词写回输入框，列表继续按新词筛选。
      input.value = item.textContent.trim();
      filter();
      paint();
    }
  }
  input.addEventListener('focus', () => { filter(); show(true); }, {signal: events.signal});
  // 输入框已经聚焦时再点一次不会再触发 focus；Esc 收起后点击仍应重新展开。
  input.addEventListener('click', () => { filter(); show(true); }, {signal: events.signal});
  input.addEventListener('keydown', event => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) { filter(); show(true); }
      else step(event.key === 'ArrowDown' ? 1 : -1);
    } else if (event.key === 'Enter') {
      const current = options()[active];
      if (open && current) { event.preventDefault(); choose(current); }
    } else if (event.key === 'Escape') {
      if (open) { event.preventDefault(); show(false); }
    }
  }, {signal: events.signal});
  list.addEventListener('pointerdown', event => {
    // 阻止输入框失焦，否则菜单会在点击生效前关闭。
    if (event.target.closest('.hj-menu-item')) event.preventDefault();
  }, {signal: events.signal});
  list.addEventListener('click', event => choose(event.target.closest('.hj-menu-item')), {signal: events.signal});
  document.addEventListener('pointerdown', event => {
    if (!open) return;
    if (!list.contains(event.target) && !host.contains(event.target)) show(false);
  }, {signal: events.signal, capture: true});
  input.addEventListener('blur', () => { if (!list.contains(document.activeElement)) show(false); }, {signal: events.signal});
  window.addEventListener('resize', () => { if (open) measure(); }, {signal: events.signal});

  return {
    get open() { return open; },
    filter,
    show: () => show(true),
    close: () => show(false),
    dispose() { dead = true; events.abort(); }
  };
}

// 组合框：可编辑输入 + 筛选菜单，选中后把结果写进输入框并交给调用方。
export function combobox({input, list, wrap = null, onSelect = () => {}, emptyText = '没有匹配项'}) {
  if (bound.has(input)) return bound.get(input);
  const suggest = suggestList({input, list, wrap, emptyText, onSelect: (value, item) => {
    input.value = item.textContent.trim();
    onSelect(value, item);
  }});
  input.addEventListener('input', () => { suggest.filter(); suggest.show(); });
  const api = {
    element: input, list,
    get open() { return suggest.open; },
    get value() { return input.value; },
    filter: suggest.filter,
    show: suggest.show,
    close: suggest.close,
    dispose() { suggest.dispose(); bound.delete(input); }
  };
  bound.set(input, api);
  return api;
}

// 开关：持续状态用 aria-checked，按下变色，不拨动也不画对勾（共同规则 §3.9）。
// 同类按钮式勾选共用这套行为，只有 ARIA 属性不同：开关用 aria-checked，勾选用 aria-pressed。
export function toggleSwitch({element, onChange = () => {}, role = 'switch', state = 'aria-checked'}) {
  if (bound.has(element)) return bound.get(element);
  const events = new AbortController();
  if (role) element.setAttribute('role', role);
  if (!element.hasAttribute(state)) element.setAttribute(state, 'false');
  function set(value) {
    element.setAttribute(state, String(!!value));
  }
  element.addEventListener('click', () => {
    if (element.disabled || element.getAttribute('aria-disabled') === 'true') return;
    const next = element.getAttribute(state) !== 'true';
    set(next);
    onChange(next);
  }, {signal: events.signal});
  entityKeyboard(element, events.signal);
  const api = {
    element,
    get checked() { return element.getAttribute(state) === 'true'; },
    set,
    dispose() { events.abort(); bound.delete(element); }
  };
  bound.set(element, api);
  return api;
}

// 单选组：组内互斥，方向键在组内移动并选中。
export function choiceGroup({element, onChange = () => {}}) {
  if (bound.has(element)) return bound.get(element);
  const events = new AbortController();
  element.setAttribute('role', 'radiogroup');
  const items = () => [...element.querySelectorAll('.hj-choice')];
  function select(target, {focus = false} = {}) {
    for (const item of items()) {
      const on = item === target;
      item.setAttribute('role', 'radio');
      item.setAttribute('aria-checked', String(on));
      item.tabIndex = on ? 0 : -1;
    }
    if (focus) target.focus({preventScroll: true});
    onChange(target, target.dataset.value ?? target.textContent.trim());
  }
  element.addEventListener('click', event => {
    const item = event.target.closest('.hj-choice');
    if (item && !item.disabled) select(item);
  }, {signal: events.signal});
  element.addEventListener('keydown', event => {
    const list = items().filter(item => !item.disabled);
    if (!list.length) return;
    const at = list.findIndex(item => item === document.activeElement);
    if (['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      event.preventDefault();
      const forward = event.key === 'ArrowRight' || event.key === 'ArrowDown';
      const next = event.key === 'Home' ? list[0]
        : event.key === 'End' ? list.at(-1)
        : list[(at + (forward ? 1 : -1) + list.length) % list.length];
      select(next, {focus: true});
    }
  }, {signal: events.signal});
  const api = {
    element,
    select: target => select(target),
    get value() { const on = items().find(item => item.getAttribute('aria-checked') === 'true'); return on ? (on.dataset.value ?? on.textContent.trim()) : null; },
    dispose() { events.abort(); bound.delete(element); }
  };
  bound.set(element, api);
  const initial = items().find(item => item.getAttribute('aria-checked') === 'true') || items()[0];
  if (initial) select(initial);
  return api;
}

// 对话框：用原生 dialog 承载焦点边界、Esc 和层叠；补上关闭动画与焦点归还。
// 抽屉与对话框共用这套行为，只换面板外观类名，避免再写一份焦点管理。
export function dialog({element, className = 'hj-dialog', onOpenChange = () => {}}) {
  if (bound.has(element)) return bound.get(element);
  const events = new AbortController();
  let dead = false, returnTo = null;
  element.classList.add(className);
  function open(trigger = document.activeElement) {
    if (dead || element.open) return;
    returnTo = trigger instanceof HTMLElement ? trigger : null;
    element.showModal();
    onOpenChange(true);
    requestAnimationFrame(() => focusables(element)[0]?.focus({preventScroll: true}));
  }
  function close() {
    if (!element.open) return;
    element.close();
  }
  element.addEventListener('close', () => {
    onOpenChange(false);
    if (returnTo?.isConnected) returnTo.focus({preventScroll: true});
    returnTo = null;
  }, {signal: events.signal});
  // 点击遮罩关闭：只认画布之外的真实点击，避免拖动选中文字时误关。
  element.addEventListener('pointerdown', event => {
    if (event.target === element) {
      const rect = element.getBoundingClientRect();
      const outside = event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom;
      if (outside) element.close();
    }
  }, {signal: events.signal});
  return {element, open, close, get isOpen() { return element.open; }, dispose() { events.abort(); bound.delete(element); }};
}

// 提示：悬停与聚焦都出现；位置固定在视口内，不推动布局。
export function tooltip({owner, content, placement = 'top'}) {
  if (bound.has(owner)) return bound.get(owner);
  const events = new AbortController();
  const tip = document.createElement('div');
  tip.className = 'hj-tooltip';
  tip.setAttribute('role', 'tooltip');
  tip.textContent = content;
  if (!owner.id) owner.id = 'hj-tip-owner-' + crypto.randomUUID();
  tip.id = owner.id + '-tip';
  document.body.append(tip);
  owner.setAttribute('aria-describedby', tip.id);
  let dead = false;

  function place() {
    const box = owner.getBoundingClientRect(), rect = tip.getBoundingClientRect();
    const gap = 8;
    const top = placement === 'bottom' ? box.bottom + gap : box.top - rect.height - gap;
    const left = Math.min(Math.max(gap, box.left + box.width / 2 - rect.width / 2), innerWidth - rect.width - gap);
    tip.style.top = Math.max(gap, top) + 'px';
    tip.style.left = left + 'px';
  }
  function set(next) {
    if (dead) return;
    tip.dataset.open = String(next);
    if (next) place();
  }
  owner.addEventListener('pointerenter', () => set(true), {signal: events.signal});
  owner.addEventListener('pointerleave', () => set(false), {signal: events.signal});
  owner.addEventListener('focus', () => set(true), {signal: events.signal});
  owner.addEventListener('blur', () => set(false), {signal: events.signal});
  owner.addEventListener('keydown', event => { if (event.key === 'Escape') set(false); }, {signal: events.signal});
  window.addEventListener('resize', () => set(false), {signal: events.signal});
  return {element: tip, show: () => set(true), hide: () => set(false), dispose() { dead = true; events.abort(); tip.remove(); bound.delete(owner); }};
}

// 通知条：非阻塞，按真实结果显示；自动消失只在明确传时启用。
export function toast({stack, message, tone = 'neutral', seconds = 0}) {
  const element = document.createElement('div');
  element.className = 'hj-toast';
  element.dataset.tone = tone;
  element.setAttribute('role', tone === 'error' ? 'alert' : 'status');
  element.textContent = message;
  stack.append(element);
  let timer = null;
  function dismiss() {
    clearTimeout(timer);
    element.remove();
  }
  if (seconds > 0) timer = setTimeout(dismiss, seconds * 1000);
  return {element, dismiss};
}

// 进度：确定进度用真实比例，未知进度标记为不确定，不伪造百分比。
export function progress({element, value = null, label = null}) {
  element.classList.add('hj-progress');
  element.setAttribute('role', 'progressbar');
  if (label) element.setAttribute('aria-label', label);
  const track = element.querySelector('.hj-progress-track') || element.appendChild(Object.assign(document.createElement('div'), {className: 'hj-progress-track'}));
  let fill = track.querySelector('.hj-progress-fill');
  if (!fill) { fill = document.createElement('div'); fill.className = 'hj-progress-fill'; track.append(fill); }
  function set(next) {
    if (next === null || next === undefined || Number.isNaN(next)) {
      element.dataset.indeterminate = 'true';
      element.removeAttribute('aria-valuenow');
      fill.style.width = '';
    } else {
      const ratio = Math.min(100, Math.max(0, next));
      element.dataset.indeterminate = 'false';
      element.setAttribute('aria-valuemin', '0');
      element.setAttribute('aria-valuemax', '100');
      element.setAttribute('aria-valuenow', String(ratio));
      fill.style.width = ratio + '%';
    }
  }
  set(value);
  return {element, set, get value() { return element.dataset.indeterminate === 'true' ? null : +element.getAttribute('aria-valuenow'); }};
}

// 气泡：点击开关，内容可交互，因此不做成提示。焦点离开与 Esc 都关闭。
export function popover({trigger, panel, onOpenChange = () => {}}) {
  if (bound.has(trigger)) return bound.get(trigger);
  const events = new AbortController();
  if (!panel.id) panel.id = 'hj-popover-' + crypto.randomUUID();
  trigger.setAttribute('aria-controls', panel.id);
  let open = false, dead = false;
  function show(next) {
    if (dead || open === next) return;
    open = next;
    panel.dataset.open = String(open);
    trigger.setAttribute('aria-expanded', String(open));
    onOpenChange(open);
  }
  trigger.addEventListener('click', event => { event.preventDefault(); show(!open); }, {signal: events.signal});
  trigger.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); show(false); }
  }, {signal: events.signal});
  panel.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); show(false); trigger.focus({preventScroll: true}); }
  }, {signal: events.signal});
  panel.addEventListener('focusout', event => {
    if (!panel.contains(event.relatedTarget) && event.relatedTarget !== trigger) show(false);
  }, {signal: events.signal});
  document.addEventListener('pointerdown', event => {
    if (!open) return;
    if (!panel.contains(event.target) && !trigger.contains(event.target)) show(false);
  }, {signal: events.signal, capture: true});
  show(false);
  return {element: panel, show: () => show(true), close: () => show(false), get open() { return open; }, dispose() { dead = true; events.abort(); bound.delete(trigger); }};
}

// 通用：让非按钮元素也能用空格/回车激活。
function entityKeyboard(element, signal) {
  element.addEventListener('keydown', event => {
    if (event.key === ' ' || event.key === 'Enter') { event.preventDefault(); element.click(); }
  }, {signal});
}

// 下拉选择：外观与下拉菜单同一套，语义走 listbox。
// 原生 select 的弹层无法与菜单统一风格，这里换成触发器 + 菜单，并保留单选语义。
export function selectMenu({root, list, onSelect = () => {}}) {
  if (bound.has(root)) return bound.get(root);
  const events = new AbortController();
  const trigger = root.querySelector('.hj-select-toggle');
  const valueNode = root.querySelector('.hj-select-value');
  let open = false, dead = false, index = -1;
  const items = () => [...list.querySelectorAll('.hj-menu-item')];
  if (!trigger || !list) throw Error('下拉选择缺少触发器或菜单');
  list.hidden = true;
  list.setAttribute('role', 'listbox');
  if (!list.id) list.id = 'hj-select-' + crypto.randomUUID();
  trigger.setAttribute('aria-haspopup', 'listbox');
  trigger.setAttribute('aria-controls', list.id);
  trigger.setAttribute('aria-expanded', 'false');

  function paint() {
    items().forEach((item, i) => {
      item.setAttribute('role', 'option');
      item.classList.toggle('is-active', i === index);
      item.tabIndex = -1;
    });
    const current = items()[index];
    if (current) {
      if (!current.id) current.id = 'hj-selected-' + crypto.randomUUID();
      trigger.setAttribute('aria-activedescendant', current.id);
    } else trigger.removeAttribute('aria-activedescendant');
  }
  function chosen() { return items().find(item => item.getAttribute('aria-selected') === 'true') || null; }
  function show(next) {
    if (dead || open === next) return;
    open = next;
    list.hidden = !open;
    root.dataset.open = String(open);
    trigger.setAttribute('aria-expanded', String(open));
    if (open) {
      // 焦点留在触发器上，当前项只由 aria-activedescendant 表示：
      // 这样列表不会出现第二处焦点环，也不会把触发器的焦点状态抢走。
      const at = items().indexOf(chosen());
      index = at >= 0 ? at : 0;
      paint();
      items()[index]?.scrollIntoView({block: 'nearest'});
    } else {
      index = -1;
      paint();
    }
  }
  function step(delta) {
    const enabled = items().filter(item => !item.disabled);
    if (!enabled.length) return;
    const at = enabled.indexOf(items()[index]);
    const next = enabled[(Math.max(0, at) + delta + enabled.length) % enabled.length];
    index = items().indexOf(next);
    paint();
    next.scrollIntoView({block: 'nearest'});
  }
  function choose(item) {
    if (!item || item.disabled) return;
    for (const other of items()) other.setAttribute('aria-selected', String(other === item));
    if (valueNode) valueNode.textContent = item.textContent.trim();
    show(false);
    trigger.focus({preventScroll: true});
    onSelect(item.dataset.value ?? item.textContent.trim(), item);
  }
  trigger.addEventListener('click', event => {
    event.preventDefault();
    if (trigger.disabled) return;
    show(!open);
  }, {signal: events.signal});
  trigger.addEventListener('keydown', event => {
    if (['ArrowDown', 'ArrowUp'].includes(event.key)) {
      event.preventDefault();
      if (!open) show(true); else step(event.key === 'ArrowDown' ? 1 : -1);
    } else if ((event.key === 'Home' || event.key === 'End') && open) {
      event.preventDefault();
      const enabled = items().filter(item => !item.disabled);
      const target = event.key === 'Home' ? enabled[0] : enabled.at(-1);
      if (target) { index = items().indexOf(target); paint(); target.scrollIntoView({block: 'nearest'}); }
    } else if (event.key === 'Escape' && open) {
      event.preventDefault();
      show(false);
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (open) choose(items()[index]); else show(true);
    } else if (event.key === 'Tab' && open) show(false);
  }, {signal: events.signal});
  // 鼠标点进列表后焦点可能在列表容器上：键盘路径同样落在这里。
  list.addEventListener('keydown', event => {
    if (event.key === 'Escape') { event.preventDefault(); show(false); trigger.focus({preventScroll: true}); }
    else if (event.key === 'ArrowDown') { event.preventDefault(); step(1); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); step(-1); }
    else if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); choose(items()[index]); }
    else if (event.key === 'Tab') show(false);
  }, {signal: events.signal});
  list.addEventListener('click', event => {
    const item = event.target.closest('.hj-menu-item');
    if (item) choose(item);
  }, {signal: events.signal});
  document.addEventListener('pointerdown', event => {
    if (!open) return;
    if (!list.contains(event.target) && !root.contains(event.target)) show(false);
  }, {signal: events.signal, capture: true});
  window.addEventListener('resize', () => show(false), {signal: events.signal});

  // 初始选中：已有的 aria-selected，否则第一项。
  const initial = chosen() || items().find(item => !item.disabled);
  for (const item of items()) item.setAttribute('aria-selected', String(item === initial));
  if (initial && valueNode) valueNode.textContent = initial.textContent.trim();
  paint();

  const api = {
    element: root, list,
    get open() { return open; },
    get value() { return chosen()?.dataset.value ?? chosen()?.textContent.trim() ?? null; },
    show: () => show(true),
    close: () => show(false),
    choose: item => choose(item),
    dispose() { dead = true; events.abort(); bound.delete(root); }
  };
  bound.set(root, api);
  return api;
}

// 侧栏导航：选中底块在项之间连续移动，用位移与尺寸过渡而不是整块淡入淡出。
export function sidenav({element, active = null, onChange = () => {}}) {
  if (bound.has(element)) return bound.get(element);
  const events = new AbortController();
  let plate = element.querySelector('.hj-sidenav-plate');
  if (!plate) {
    plate = document.createElement('span');
    plate.className = 'hj-sidenav-plate';
    plate.setAttribute('aria-hidden', 'true');
    element.prepend(plate);
  }
  const links = () => [...element.querySelectorAll('.hj-sidenav-link')];
  let dead = false, target = null;
  // 底块位置按元素在容器内的相对坐标算，容器滚动或缩放后重算即可。
  function move(link, animated = true) {
    if (dead) return;
    target = link;
    if (!link) { plate.style.opacity = '0'; return; }
    const box = element.getBoundingClientRect(), box2 = link.getBoundingClientRect();
    if (!animated) plate.style.transition = 'none';
    plate.style.opacity = '1';
    plate.style.transform = 'translate(' + (box2.left - box.left) + 'px,' + (box2.top - box.top) + 'px)';
    plate.style.width = box2.width + 'px';
    plate.style.height = box2.height + 'px';
    if (!animated) requestAnimationFrame(() => { plate.style.transition = ''; });
  }
  function select(link, {animated = true, focus = false} = {}) {
    if (dead) return;
    for (const other of links()) {
      if (other === link) other.setAttribute('aria-current', 'page');
      else other.removeAttribute('aria-current');
    }
    move(link, animated);
    if (focus) link?.focus({preventScroll: true});
    onChange(link);
  }
  for (const link of links()) {
    link.addEventListener('click', event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      select(link);
    }, {signal: events.signal});
    link.addEventListener('keydown', event => {
      if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
      const list = links(), at = list.indexOf(link);
      event.preventDefault();
      const next = event.key === 'Home' ? list[0]
        : event.key === 'End' ? list.at(-1)
        : list[(at + (event.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length];
      select(next, {focus: true});
    }, {signal: events.signal});
  }
  window.addEventListener('resize', () => move(target, false), {signal: events.signal});
  const api = {
    element, plate, select,
    get current() { return links().find(link => link.getAttribute('aria-current') === 'page') || null; },
    layout(animated = false) { move(target, animated); },
    dispose() { dead = true; events.abort(); bound.delete(element); }
  };
  bound.set(element, api);
  // 容器可能仍在 hidden 里，量不到尺寸；标记目标后由调用方在可见时调用 layout()。
  const initial = active || api.current || links()[0];
  if (initial) select(initial, {animated: false});
  if (!plate.getBoundingClientRect().width) api.pending = true;
  return api;
}

// 表格排序：aria-sort 写在列头上，按钮只负责触发；排序结果由调用方提供。
export function tableSort({table, onSort = () => {}}) {
  if (bound.has(table)) return bound.get(table);
  const events = new AbortController();
  const headers = () => [...table.querySelectorAll('th[data-sort]')];
  headers().forEach(head => {
    head.querySelector('.hj-table-sort')?.addEventListener('click', () => {
      const next = head.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending';
      for (const other of headers()) other.removeAttribute('aria-sort');
      head.setAttribute('aria-sort', next);
      onSort(head.dataset.sort, next);
    }, {signal: events.signal});
  });
  return {
    element: table,
    get state() { const on = headers().find(head => head.hasAttribute('aria-sort')); return on ? {key: on.dataset.sort, direction: on.getAttribute('aria-sort')} : null; },
    dispose() { events.abort(); bound.delete(table); }
  };
}

// 搜索框：输入框 + 清空入口 + 可选的候选浮层。
// 传 list 时，候选按输入实时筛选并以浮层出现在输入框下方；不传就只是普通搜索。
export function searchField({input, clear, list = null, onInput = () => {}, onSelect = null}) {
  if (bound.has(input)) return bound.get(input);
  const events = new AbortController();
  const sync = () => { clear.hidden = input.value === ''; };
  const emit = () => { sync(); onInput(input.value); };
  // 选中候选时把词写回输入框并照常触发筛选回调，列表随即收起。
  const suggest = list ? suggestList({input, list, wrap: input.parentElement, emptyText: '没有匹配的场次',
    onSelect: (value, item) => {
      input.value = item.textContent.trim();
      onSelect?.(value, item);
      emit();
      suggest.filter();
    }}) : null;
  input.addEventListener('input', () => { emit(); if (suggest) { suggest.filter(); suggest.show(); } }, {signal: events.signal});
  clear.addEventListener('click', () => {
    input.value = '';
    emit();
    input.focus({preventScroll: true});
    if (suggest) { suggest.filter(); suggest.show(); }
  }, {signal: events.signal});
  input.addEventListener('keydown', event => {
    if (event.key === 'Escape' && input.value !== '') {
      event.preventDefault();
      input.value = '';
      emit();
      if (suggest) suggest.filter();
    }
  }, {signal: events.signal});
  sync();
  return {
    element: input,
    get value() { return input.value; },
    filter: () => suggest?.filter(),
    dispose() { suggest?.dispose(); events.abort(); bound.delete(input); }
  };
}
// 密码：只切换输入的可见类型，值本身不动，也不复制到别处。
// 按钮外观交给调用方：传 render(visible) 自行换图标或文字，不传就只改 aria 状态。
export function passwordField({input, toggle, render = null}) {
  if (bound.has(input)) return bound.get(input);
  const events = new AbortController();
  const paint = visible => {
    toggle.setAttribute('aria-pressed', String(visible));
    toggle.setAttribute('aria-label', visible ? '隐藏密码' : '显示密码');
    input.type = visible ? 'text' : 'password';
    render?.(visible, toggle);
  };
  toggle.addEventListener('click', () => paint(toggle.getAttribute('aria-pressed') !== 'true'), {signal: events.signal});
  paint(input.type === 'text');
  return {element: input, get visible() { return input.type === 'text'; }, dispose() { events.abort(); bound.delete(input); }};
}

// 数字输入：步进到边界就停，同时把按钮置为不可用，避免连点无效。
export function numberField({input, step = 1, min = -Infinity, max = Infinity}) {
  if (bound.has(input)) return bound.get(input);
  const events = new AbortController();
  const decrement = input.parentElement.querySelector('[data-step="-1"]');
  const increment = input.parentElement.querySelector('[data-step="1"]');
  const read = () => (input.value === '' ? NaN : Number(input.value));
  const paint = () => {
    const value = read();
    if (decrement) decrement.disabled = !(Number.isNaN(value) ? max > min : value > min);
    if (increment) increment.disabled = !(Number.isNaN(value) ? max > min : value < max);
  };
  function set(next) {
    const value = Math.min(max, Math.max(min, next));
    input.value = String(value);
    paint();
    input.dispatchEvent(new Event('input', {bubbles: true}));
  }
  for (const button of [decrement, increment].filter(Boolean)) {
    button.addEventListener('click', () => {
      const current = read();
      set((Number.isNaN(current) ? min : current) + step * Number(button.dataset.step));
    }, {signal: events.signal});
  }
  input.addEventListener('input', paint, {signal: events.signal});
  paint();
  return {element: input, set, get value() { return read(); }, dispose() { events.abort(); bound.delete(input); }};
}

// 步骤条：当前步骤用 aria-current，已完成用状态标记；两者不混用同一属性。
export function steps({element, index = 0, onChange = () => {}}) {
  if (bound.has(element)) return bound.get(element);
  const events = new AbortController();
  const items = () => [...element.querySelectorAll('.hj-step')];
  function set(at) {
    const list = items();
    list.forEach((item, i) => {
      // aria-current 表达当前步骤，完成态靠 data-state；不再另写 aria-label，
      // 免得覆盖可见文字后读屏与屏幕看到的不是同一句。
      if (i === at) item.setAttribute('aria-current', 'step'); else item.removeAttribute('aria-current');
      if (i < at) item.dataset.state = 'done'; else delete item.dataset.state;
    });
    onChange(Math.max(0, Math.min(list.length - 1, at)), list);
  }
  set(index);
  return {element, set, get index() { const on = items().findIndex(item => item.getAttribute('aria-current') === 'step'); return on; }, dispose() { events.abort(); bound.delete(element); }};
}

// 上传：拖放与点击选择结果一致；只报告本地选中的文件，不上传。
export function upload({drop, input, list, onFiles = () => {}}) {
  if (bound.has(drop)) return bound.get(drop);
  const events = new AbortController();
  const size = bytes => bytes < 1024 * 1024 ? Math.max(1, Math.round(bytes / 1024)) + ' KB' : (bytes / 1024 / 1024).toFixed(1) + ' MB';
  function render(files) {
    list.replaceChildren();
    for (const file of files) {
      const item = document.createElement('li');
      item.className = 'hj-file-item';
      const name = document.createElement('span'); name.className = 'hj-file-name'; name.textContent = file.name;
      const weight = document.createElement('span'); weight.className = 'hj-file-size'; weight.textContent = size(file.size);
      const remove = document.createElement('button'); remove.className = 'hj-tag-close'; remove.setAttribute('aria-label', '移除 ' + file.name); remove.textContent = '×';
      remove.addEventListener('click', () => { const kept = files.filter(other => other !== file); render(kept); onFiles(kept); });
      item.append(name, weight, remove);
      list.append(item);
    }
    onFiles(files);
  }
  drop.addEventListener('click', () => input.click(), {signal: events.signal});
  drop.addEventListener('keydown', event => { if (event.key === ' ' || event.key === 'Enter') { event.preventDefault(); input.click(); } }, {signal: events.signal});
  for (const type of ['dragenter', 'dragover']) drop.addEventListener(type, event => { event.preventDefault(); drop.dataset.dragover = 'true'; }, {signal: events.signal});
  for (const type of ['dragleave', 'drop']) drop.addEventListener(type, () => { delete drop.dataset.dragover; }, {signal: events.signal});
  drop.addEventListener('drop', event => { event.preventDefault(); render([...event.dataTransfer.files]); }, {signal: events.signal});
  input.addEventListener('change', () => render([...input.files]), {signal: events.signal});
  return {element: drop, get files() { return [...list.querySelectorAll('.hj-file-name')].map(node => node.textContent); }, dispose() { events.abort(); bound.delete(drop); }};
}

// 标签输入：回车或逗号成词，退格在空输入时删去最后一个。
export function tagInput({element, input, tags, onChange = () => {}}) {
  if (bound.has(element)) return bound.get(element);
  const events = new AbortController();
  const current = () => [...tags.querySelectorAll('.hj-tag')].map(tag => tag.dataset.value ?? tag.textContent.trim());
  // 页面里写死的初始标签也要能移除，否则同一个控件出现两种行为。
  function wire(tag) {
    const word = tag.dataset.value ?? tag.firstChild?.textContent?.trim() ?? '';
    tag.dataset.value ??= word;
    const close = tag.querySelector('.hj-tag-close');
    if (!close || close.dataset.hjBound === 'true') return;
    close.dataset.hjBound = 'true';
    close.addEventListener('click', () => { tag.remove(); onChange(current()); });
  }
  function add(text) {
    const word = text.trim();
    if (!word) return;
    if (current().includes(word)) { input.value = ''; return; }
    const tag = document.createElement('span');
    tag.className = 'hj-tag';
    tag.dataset.value = word;
    tag.append(document.createTextNode(word));
    const close = document.createElement('button');
    close.className = 'hj-tag-close'; close.setAttribute('aria-label', '移除 ' + word); close.textContent = '×';
    tag.append(close);
    tags.prepend(tag);
    wire(tag);
    input.value = '';
    onChange(current());
  }
  tags.querySelectorAll('.hj-tag').forEach(wire);
  input.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ',' || event.key === '，') { event.preventDefault(); add(input.value); }
    else if (event.key === 'Backspace' && input.value === '') {
      const last = tags.querySelector('.hj-tag');
      if (last) { event.preventDefault(); last.remove(); onChange(current()); }
    }
  }, {signal: events.signal});
  input.addEventListener('blur', () => { if (input.value.trim()) add(input.value); }, {signal: events.signal});
  return {element, get value() { return current(); }, add, dispose() { events.abort(); bound.delete(element); }};
}

export function disposeAll() {
  for (const controller of [...openMenus]) controller.dispose();
  openMenus.clear();
}
