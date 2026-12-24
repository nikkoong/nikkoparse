/** The values of one document, listed beside it. */

import { button, el, iconButton, toast } from './dom.js';

export function drawFields(ctx, filename) {
  const { state } = ctx;
  const row = state.rows.find((r) => r.filename === filename);
  if (!state.fields.length) {
    return el('p', { class: 'muted pad' }, 'No fields yet. Select a value in the document, such as a total or a date.');
  }
  return el('ul', { class: 'values' }, state.fields.map((field) => drawField(ctx, field, row, filename)));
}

function drawField(ctx, field, row, filename) {
  const cell = row.cells[field.field_id];
  const input = el('input', {
    type: 'text', value: cell.value ?? '', 'aria-label': field.label, 'data-key': `value-${field.field_id}`,
    placeholder: cell.checked ? 'Not in this document' : 'Not found', autocomplete: 'off',
    onfocus: () => highlight(ctx, field.field_id),
    onchange: () => {
      if (input.value.trim() !== (cell.value ?? '')) ctx.setValue(field, filename, input.value);
    },
    onkeydown: (e) => {
      if (e.key === 'Enter') input.blur();
    },
  });
  const own = cell.status === 'typed';
  return el('li', { class: `${cell.status}${field.field_id === ctx.state.field ? ' current' : ''}` },
    el('div', { class: 'value-head' },
      el('button', { type: 'button', class: 'name', onclick: () => highlight(ctx, field.field_id, true) }, field.label),
      own && iconButton('undo', `Go back to the value that was found for ${field.label}`, () => ctx.setValue(field, filename, null)),
      iconButton('edit', `Edit ${field.label}`, () => ctx.editField(field))),
    input,
    cell.error && el('p', { class: 'error' }, cell.error),
    own && el('p', { class: 'muted' }, cell.value ? 'Typed by you' : 'Left blank by you'),
    cell.attention && cell.unsure && el('p', { class: 'warm' }, 'Check this one'),
    cell.attention && el('div', { class: 'verdicts' },
      cell.value !== null && button('Looks right', () => ctx.setChecked(field, filename, true), { class: 'btn small' }),
      button('Not in this document', () => ctx.notHere(field, filename), { class: 'btn small' })),
    cell.checked && el('p', { class: 'muted' },
      cell.value ? 'Checked by you' : 'Marked as not in this document',
      button('Undo', () => ctx.setChecked(field, filename, false), { class: 'link', 'aria-label': `Uncheck ${field.label}` })),
    cell.status === 'found' && !cell.checked && cell.choices.length > 1 && el('div', { class: 'choices' },
      el('span', { class: 'muted' }, 'Also here:'),
      cell.choices.slice(1).map((c) => button(c, () => ctx.setValue(field, filename, c), { class: 'chip' }))));
}

export function highlight(ctx, fieldId, scroll = false) {
  ctx.state.field = fieldId;
  document.querySelectorAll('.view-box [data-field]').forEach((m) => {
    m.classList.toggle('current', m.dataset.field === fieldId);
    if (m instanceof SVGElement && m.dataset.field === fieldId) m.parentNode.append(m); // on top
  });
  const mark = document.querySelector('.view-box .current');
  if (scroll && !mark) toast('That value is not in the text of this document.');
  mark?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
