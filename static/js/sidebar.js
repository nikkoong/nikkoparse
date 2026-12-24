/** The list of documents, under the names of their layouts when there are several. */

import { button, el, icon, iconButton } from './dom.js';
import { layoutDialog, several } from './layouts.js';

export const locked = (file) => /password/.test(file.error || '');

export function entry(ctx, name, filename, sign) {
  return el('button', {
    type: 'button', class: 'entry', 'data-key': `entry-${filename || ''}`,
    'aria-current': ctx.state.view === filename ? 'true' : null,
    onclick: () => ctx.open(filename),
  }, icon(sign), el('span', {}, name));
}

export function documentList(ctx, { unlock, remove }) {
  const { state } = ctx;
  const { files } = state.project;
  const item = (file) => el('li', { class: file.parsed ? 'file' : 'file failed' },
    file.parsed
      ? entry(ctx, file.filename, file.filename, 'doc')
      : el('div', { class: 'entry' }, icon(locked(file) ? 'lock' : 'warn'),
        el('span', {}, file.filename, el('small', {}, file.error || 'Could not be read'))),
    locked(file) && button('Unlock', () => unlock(file), { class: 'btn small' }),
    iconButton('trash', `Remove ${file.filename}`, () => remove(file)));
  const reading = state.reading.map((name) =>
    el('li', { class: 'file reading' }, el('div', { class: 'entry' }, el('i', { class: 'spinner' }), el('span', {}, name))));

  if (!several(state)) return [el('h2', {}, 'Documents'), el('ul', {}, files.map(item), reading)];
  const loose = files.filter((f) => !state.layouts.some((one) => one.id === f.layout));
  return [
    state.layouts.map((layout) => [
      el('div', { class: 'group-head' },
        el('h2', { title: layout.name }, layout.name),
        iconButton('more', `Rename or merge ${layout.name}`, () => layoutDialog(ctx, layout), { 'data-key': `group-${layout.id}` })),
      el('ul', { 'aria-label': layout.name }, files.filter((f) => f.layout === layout.id).map(item)),
    ]),
    (loose.length > 0 || reading.length > 0) && [el('h2', {}, 'Other'), el('ul', {}, loose.map(item), reading)],
  ];
}
