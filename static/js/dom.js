/** Building the page. Text from documents only ever goes in as text, never as HTML. */

const SVG = 'http://www.w3.org/2000/svg';

const ICONS = {
  back: 'M15 5l-7 7 7 7',
  plus: 'M12 5v14M5 12h14',
  close: 'M6 6l12 12M18 6L6 18',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  edit: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4',
  export: 'M12 15V4M8 8l4-4 4 4M5 13v7h14v-7',
  table: 'M4 5h16v14H4zM4 10h16M4 15h16M10 5v14',
  doc: 'M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6',
  warn: 'M12 4l9 16H3zM12 10v4M12 17v.5',
  lock: 'M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3',
  left: 'M19 12H5M11 6l-6 6 6 6',
  right: 'M5 12h14M13 6l6 6-6 6',
  undo: 'M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3',
  more: 'M6 12h.01M12 12h.01M18 12h.01',
  up: 'M12 19V5M6 11l6-6 6 6',
  down: 'M12 5v14M6 13l6 6 6-6',
};

/**
 * Make an element: el('button', { class: 'btn', onclick: save }, 'Save').
 * Properties that start with "on" are listeners; null and false leave one out.
 */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'value') node.value = value;
    else if (key === 'checked' || key === 'selected' || key === 'open') node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...present(children));
  return node;
}

const present = (children) => children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false);

/** Replace what is inside an element, leaving out null and false like `el` does. */
export const fill = (node, ...children) => node.replaceChildren(...present(children));

export function icon(name) {
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', 'icon');
  const path = document.createElementNS(SVG, 'path');
  path.setAttribute('d', ICONS[name]);
  svg.append(path);
  return svg;
}

export const iconButton = (name, label, onclick, props = {}) =>
  el('button', { type: 'button', class: 'icon-btn', 'aria-label': label, title: label, onclick, ...props }, icon(name));

export const button = (label, onclick, props = {}) =>
  el('button', { type: 'button', class: 'btn', onclick, ...props }, label);

export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** A message at the foot of the window, with an optional way to take it back. */
export function toast(message, action) {
  const box = el('div', { class: 'toast' }, el('span', {}, message));
  const close = () => box.remove();
  if (action) {
    box.append(
      button(action.label, () => {
        close();
        attempt(action.run);
      }, { class: 'link' })
    );
  }
  const host = document.getElementById('toasts');
  host.replaceChildren(box);
  setTimeout(close, action ? 9000 : 5000);
}

/** Run something that may fail, and say so if it does. Returns undefined then. */
export async function attempt(work) {
  try {
    return await work();
  } catch (error) {
    toast(error.message);
    return undefined;
  }
}

/** A modal dialog. The browser keeps focus inside and closes it on Escape. */
export function dialog(title, build, { wide = false } = {}) {
  const box = el('dialog', { class: wide ? 'dialog wide' : 'dialog', 'aria-label': title });
  const close = () => box.close();
  box.append(
    el('header', {}, el('h2', {}, title), iconButton('close', 'Close', close)),
    el('div', { class: 'dialog-body' }, build(close))
  );
  box.addEventListener('close', () => box.remove());
  box.addEventListener('mousedown', (e) => {
    if (e.target === box) close();
  });
  document.body.append(box);
  box.showModal();
  box.querySelector('[autofocus]')?.focus();
  return close;
}

/** Ask before something that cannot be undone. Resolves to true or false. */
export function confirm(title, message, verb) {
  return new Promise((resolve) => {
    let answer = false;
    const close = dialog(title, () => [
      el('p', {}, message),
      el('div', { class: 'actions' },
        button('Cancel', () => close(), { autofocus: true }),
        button(verb, () => {
          answer = true;
          close();
        }, { class: 'btn danger' })),
    ]);
    document.querySelector('dialog:last-of-type').addEventListener('close', () => resolve(answer));
  });
}

/** Ask for one line of text. Calls `save` with it, and stays open if that fails. */
export function ask(title, label, { value = '', verb = 'Save', type = 'text', hint = '' }, save) {
  const close = dialog(title, () => {
    const input = el('input', { type, value, autofocus: true, autocomplete: 'off', required: true });
    const error = el('p', { class: 'error', role: 'alert' });
    return el('form', {
      class: 'form',
      onsubmit: async (e) => {
        e.preventDefault();
        try {
          await save(input.value);
          close();
        } catch (problem) {
          error.textContent = problem.message;
        }
      },
    },
    el('label', {}, label, input),
    hint && el('p', { class: 'muted' }, hint),
    error,
    el('div', { class: 'actions' }, button('Cancel', () => close()), button(verb, null, { type: 'submit', class: 'btn primary' })));
  });
}

export function themePicker() {
  const names = { auto: 'Auto', light: 'Light', dark: 'Dark' };
  const group = el('div', { class: 'segmented', role: 'group', 'aria-label': 'Appearance' });
  const draw = () =>
    group.replaceChildren(
      ...Object.entries(names).map(([key, name]) =>
        button(name, () => {
          window.nikkoTheme.set(key);
          draw();
        }, { class: '', 'aria-pressed': String(window.nikkoTheme.get() === key) })
      )
    );
  draw();
  return group;
}
