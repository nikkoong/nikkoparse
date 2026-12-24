import { button, el, fill, icon, iconButton, plural } from './dom.js';
import { gridKeys } from './grid.js';
import { sortRows } from './sort.js';

const SEARCH_FROM = 8; // documents before a search box is worth its room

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
      : drawSheet(ctx));
}

/** The table with what stands above it: what is waiting, the search and the switch. */
function drawSheet(ctx) {
  const { state } = ctx;
  const { fields, rows, table: view } = state;
  const needing = rows.filter((row) => fields.some((f) => row.cells[f.field_id].attention));
  const head = el('thead');
  const body = el('tbody');
  const table = el('table', { role: 'grid', 'aria-label': 'Values' }, head, body);
  const settle = gridKeys(table, view.cursor);
  const said = el('p', { class: 'muted', role: 'status' });

  const show = () => {
    const query = rows.length >= SEARCH_FROM ? view.query.trim().toLowerCase() : '';
    const wanted = (view.needs ? needing : rows).filter((row) => row.filename.toLowerCase().includes(query));
    fill(head, headRow(ctx, show));
    fill(body, sortRows(wanted, fields, view.sort).map((row) => el('tr', { 'data-file': row.filename },
      el('th', { scope: 'row' },
        el('button', { type: 'button', 'data-key': `cell:${row.filename}:0`, onclick: () => ctx.open(row.filename) }, row.filename)),
      fields.map((f, i) => drawCell(ctx, row, f, i + 1)))));
    let note = 'Choose a value to see it in its document.';
    if (!wanted.length) note = view.needs && !query ? 'Nothing needs checking.' : 'No document matches.';
    else if (wanted.length < rows.length) note = `${wanted.length} of ${plural(rows.length, 'document')} shown.`;
    said.textContent = note;
    settle();
  };

  const search = rows.length >= SEARCH_FROM && el('input', {
    type: 'search', value: view.query, placeholder: 'Search by name', 'aria-label': 'Search documents by name', 'data-key': 'search',
    oninput: (e) => {
      view.query = e.target.value;
      show();
    },
  });
  const filter = (needs, name) => button(name, (e) => {
    view.needs = needs;
    for (const other of e.target.parentNode.children) other.setAttribute('aria-pressed', String(other === e.target));
    show();
  }, { class: null, 'aria-pressed': String(view.needs === needs), 'data-key': `filter-${needs}` });
  const scroller = el('div', {
    class: 'scroller',
    onscroll: (e) => {
      view.scroll = [e.target.scrollLeft, e.target.scrollTop];
    },
  }, table);
  show();
  queueMicrotask(() => scroller.scrollTo(...view.scroll));

  return el('section', { class: 'sheet' },
    drawWaiting(ctx),
    el('div', { class: 'sheet-tools' },
      search,
      el('div', { class: 'segmented', role: 'group', 'aria-label': 'Show' },
        filter(false, 'All'),
        filter(true, `Needs checking (${needing.length})`))),
    scroller,
    said);
}

/** Column names sort the table: ascending, descending, then the order of the documents. */
function headRow(ctx, show) {
  const { fields, table: view } = ctx.state;
  const column = (id, name, index, field) => {
    const direction = view.sort?.column === id ? view.sort.direction : 0;
    const sort = () => {
      view.sort = direction === 0 ? { column: id, direction: 1 } : direction === 1 ? { column: id, direction: -1 } : null;
      show();
      document.querySelector(`[data-key="head:${index}"]`).focus();
    };
    return el('th', { scope: 'col', class: field?.value_type, 'aria-sort': ['descending', 'none', 'ascending'][direction + 1] },
      el('div', { class: 'col-head' },
        el('button', { type: 'button', class: 'sort', 'data-key': `head:${index}`, title: `Sort by ${name}`, onclick: sort },
          name, direction !== 0 && icon(direction === 1 ? 'up' : 'down')),
        field && iconButton('edit', `Edit ${name}`, () => ctx.editField(field), { class: 'icon-btn edit', 'data-key': `edit:${index}` })));
  };
  return el('tr', {},
    column('filename', 'Document', 0),
    fields.map((f, i) => column(f.field_id, f.label, i + 1, f)));
}

function drawCell(ctx, row, field, index) {
  const cell = row.cells[field.field_id];
  const doubt = cell.attention && cell.value !== null;
  let note = STATUS[cell.status];
  if (cell.checked) note = 'checked by you';
  else if (doubt) note = cell.choices.length > 1 ? `${cell.choices.length} possible values` : 'worth checking';
  const state = `${cell.status}${doubt ? ' unsure' : ''}${cell.attention && !cell.value ? ' blank' : ''}`;
  return el('td', { class: `${field.value_type} ${state}` },
    el('button', {
      type: 'button',
      'data-key': `cell:${row.filename}:${index}`,
      title: cell.error || `Show in ${row.filename} (${note})`,
      'aria-label': `${field.label}: ${cell.value || 'none'}, ${note}`,
      onclick: () => ctx.open(row.filename, field.field_id),
    }, cell.value || '–'));
}

/** How much is blank or doubtful, and the way to go through it. */
function drawWaiting(ctx) {
  const { fields, rows, gaps } = ctx.state;
  const waiting = rows.flatMap((row) => fields.map((f) => row.cells[f.field_id])).filter((cell) => cell.attention);
  const blank = waiting.filter((cell) => !cell.value).length;
  const doubt = waiting.length - blank;
  if (!gaps.length) return el('p', { class: 'waiting muted' }, 'Nothing left to check.');
  return el('div', { class: 'waiting notice' },
    el('p', {},
      el('strong', {}, `${plural(gaps.length, 'thing')} to check`),
      ' ',
      el('span', { class: 'muted' }, [
        blank && `${plural(blank, 'value')} blank`,
        doubt && `${doubt} marked with a dot could be wrong`,
      ].filter(Boolean).join(', '))),
    button(gaps.length === 1 ? 'Go through it' : 'Go through them', ctx.fill.start,
      { class: 'btn primary', 'data-key': 'go-through' }));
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
