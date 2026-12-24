/** Layouts: the groups of documents that are arranged alike. */

import { api } from './api.js';
import { attempt, button, dialog, el, plural, toast } from './dom.js';

/** With one layout there is nothing to choose, so nothing about layouts is shown. */
export const several = (state) => state.layouts.length > 1;

/** Rename a layout, or join it to another. */
export function layoutDialog(ctx, layout) {
  const { state } = ctx;
  const others = state.layouts.filter((one) => one.id !== layout.id);
  const close = dialog('Layout', () => {
    const name = el('input', { type: 'text', value: layout.name, required: true, autofocus: true, autocomplete: 'off' });
    const into = el('select', {}, others.map((one) => el('option', { value: one.id }, one.name)));
    const change = async (send, said) => {
      if ((await attempt(send)) === undefined) return;
      close();
      await ctx.refresh({ suggest: true });
      toast(said);
    };
    return [
      el('p', { class: 'muted' }, `${plural(layout.count, 'document')} arranged alike. What is learned from one is used on the others.`),
      el('form', {
        class: 'joined',
        onsubmit: (e) => {
          e.preventDefault();
          change(() => api.renameLayout(state.id, layout.id, name.value), 'Renamed.');
        },
      }, el('label', {}, 'Name', name), button('Rename', null, { type: 'submit' })),
      el('div', { class: 'joined' },
        el('label', {}, 'Merge into', into),
        button('Merge', () => change(
          () => api.mergeLayout(state.id, layout.id, into.value),
          `${layout.name} is now part of ${into.selectedOptions[0].textContent}.`))),
    ];
  });
}

/** The select that puts a document in another layout, or in one of its own. */
export function layoutSelect(ctx, filename) {
  const { state } = ctx;
  const row = state.rows.find((r) => r.filename === filename);
  return el('select', {
    'aria-label': `Layout of ${filename}`, 'data-key': 'layout',
    onchange: async (e) => {
      const select = e.target;
      const name = select.selectedOptions[0].textContent;
      if ((await attempt(() => api.moveFile(state.id, filename, select.value))) === undefined) return;
      await ctx.refresh({ suggest: true });
      toast(select.value === 'new' ? `${filename} has a layout of its own now.` : `Moved ${filename} to ${name}.`);
    },
  },
  state.layouts.map((one) => el('option', { value: one.id, selected: one.id === row.layout }, one.name)),
  el('option', { value: 'new' }, 'New layout'));
}
