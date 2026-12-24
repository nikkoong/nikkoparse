import { button, el, icon, plural } from './dom.js';

const STATUS = {
  found: 'found',
  picked: 'picked by you',
  typed: 'typed by you',
  missing: 'not found',
};

/** Every document as a row, every field as a column. */
export function drawTable(ctx) {
  const { fields, rows, suggestions, project, reading } = ctx.state;

  if (!project.files.length && !reading.length) {
    return el('section', { class: 'empty' },
      el('h2', {}, 'Add some PDFs'),
      el('p', {}, 'Drop them anywhere in this window. Choose documents of the same kind, so that the same values can be found in all of them.'),
      button('Choose PDFs', ctx.chooseFiles, { class: 'btn primary' }));
  }
  if (!rows.length) return el('section', { class: 'empty' }, !reading.length && el('p', {}, 'None of these documents could be read.'));

  return el('div', { class: 'stack' },
    suggestions.length > 0 && drawSuggestions(ctx),
    fields.length === 0
      ? el('section', { class: 'empty' },
        el('h2', {}, suggestions.length ? 'Or pick your own' : 'Pick the values you want'),
        el('p', {}, 'Open a document and select a value. nikkoParse looks at the words around it and finds the same value in the others.'),
        button(`Open ${rows[0].filename}`, () => ctx.open(rows[0].filename)))
      : el('section', { class: 'sheet' },
        el('div', { class: 'scroller', tabindex: '0', role: 'region', 'aria-label': 'Values' },
          el('table', {},
            el('thead', {}, el('tr', {},
              el('th', { scope: 'col' }, 'Document'),
              fields.map((f) => el('th', { scope: 'col' },
                el('button', {
                  type: 'button', 'data-key': `head-${f.field_id}`, title: `Edit ${f.label}`, onclick: () => ctx.editField(f),
                }, f.label, icon('edit')))))),
            el('tbody', {}, rows.map((row) => el('tr', {},
              el('th', { scope: 'row' }, el('button', { type: 'button', onclick: () => ctx.open(row.filename) }, row.filename)),
              fields.map((f) => drawCell(ctx, row, f))))))),
        el('p', { class: 'muted' }, summary(fields, rows))));
}

function drawCell(ctx, row, field) {
  const cell = row.cells[field.field_id];
  const note = cell.choices.length > 1 && cell.unsure ? `${cell.choices.length} possible values` : cell.unsure ? 'worth checking' : STATUS[cell.status];
  return el('td', { class: `${field.value_type} ${cell.status}${cell.unsure ? ' unsure' : ''}` },
    el('button', {
      type: 'button',
      title: cell.error || `Show in ${row.filename} (${note})`,
      'aria-label': `${field.label}: ${cell.value || 'none'}, ${note}`,
      onclick: () => ctx.open(row.filename, field.field_id),
    }, cell.value || '–'));
}

function summary(fields, rows) {
  let missing = 0;
  let unsure = 0;
  for (const row of rows) {
    for (const f of fields) {
      const cell = row.cells[f.field_id];
      if (cell.status === 'missing') missing += 1;
      else if (cell.unsure) unsure += 1;
    }
  }
  return [
    missing ? `${plural(missing, 'value')} not found.` : 'Every value was found.',
    unsure ? `${plural(unsure, 'value')} marked with a dot could be wrong, so check ${unsure === 1 ? 'it' : 'them'} first.` : '',
    'Choose a value to see it in its document.',
  ].filter(Boolean).join(' ');
}

function drawSuggestions(ctx) {
  const { suggestions, fields } = ctx.state;
  const list = el('ul', { class: 'suggestions' }, suggestions.map((s) =>
    el('li', {},
      el('button', { type: 'button', onclick: () => ctx.acceptFields([s]), 'aria-label': `Add ${s.label}` },
        el('strong', {}, s.label),
        el('span', { class: 'sample' }, s.samples[0]),
        el('span', { class: 'muted' }, `in ${s.found} of ${s.of}`),
        icon('plus')))));
  const head = el('summary', {}, 'Suggested fields', el('span', { class: 'count' }, suggestions.length));
  return el('details', { class: 'panel', open: fields.length === 0 },
    head,
    list,
    suggestions.length > 1 && button(`Add all ${suggestions.length}`, () => ctx.acceptFields(suggestions)));
}
