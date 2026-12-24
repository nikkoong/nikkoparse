import { api } from './api.js';
import { ask, attempt, button, el, icon, iconButton, plural, toast } from './dom.js';

const texts = new Map();

/** Python counts characters; JavaScript counts some, such as emoji, twice. */
function converter(text) {
  const units = [0];
  for (const ch of text) units.push(units[units.length - 1] + ch.length);
  if (units.length === text.length + 1) return { toJs: (i) => i, toPython: (i) => i };
  return { toJs: (i) => units[i], toPython: (i) => units.indexOf(i) };
}

/** One document: its text, with the values marked, beside the list of fields. */
export function drawDocument(ctx) {
  const { state } = ctx;
  const filename = state.view;
  const key = `${state.id}/${filename}/${state.project.files.find((f) => f.filename === filename)?.added_at}`;
  const page = el('pre', { class: 'page', tabindex: '0', 'aria-label': `Text of ${filename}` });
  const picker = el('div', { class: 'picker' });
  const byHand = () =>
    ask('Add a field', 'Name', { verb: 'Add', hint: 'An empty column. Type its values, or select them in the documents.' },
      async (label) => {
        const [field] = await api.acceptFields(state.id, [{ label }]);
        state.field = field.field_id;
        await ctx.refresh();
      });
  const inspector = el('aside', { class: 'inspector', 'aria-label': 'Values in this document' },
    picker, drawFields(ctx, filename),
    el('div', { class: 'pad' }, button('Add an empty field', byHand, { class: 'link' })));
  const row = state.rows.find((r) => r.filename === filename);

  const show = (text) => {
    fillPage(ctx, page, text, row);
    watchSelection(ctx, page, picker, text, filename);
    const mark = state.field && page.querySelector(`[data-field="${CSS.escape(state.field)}"]`);
    if (mark) requestAnimationFrame(() => mark.scrollIntoView({ block: 'center', inline: 'nearest' }));
  };
  if (texts.has(key)) show(texts.get(key));
  else {
    page.textContent = 'Opening…';
    attempt(() => api.fileText(state.id, filename)).then((text) => {
      if (text === undefined) return;
      texts.set(key, text);
      show(text);
    });
  }
  return el('div', { class: 'reader' },
    el('section', { class: 'paper' },
      el('p', { class: 'muted hint' }, 'Select a value to make it a field, or to correct one.'),
      page),
    inspector);
}

function fillPage(ctx, page, text, row) {
  const { toJs } = converter(text);
  const marks = ctx.state.fields
    .map((f) => ({ field: f, cell: row?.cells[f.field_id] }))
    .filter(({ cell }) => cell && cell.start !== null && cell.end !== null)
    // The field being looked at wins if two share a value
    .sort((a, b) => a.cell.start - b.cell.start || (b.field.field_id === ctx.state.field) - (a.field.field_id === ctx.state.field));
  const parts = [];
  let at = 0;
  for (const { field, cell } of marks) {
    const [start, end] = [toJs(cell.start), toJs(cell.end)];
    if (start < at) continue;
    parts.push(text.slice(at, start));
    parts.push(el('mark', {
      'data-field': field.field_id, title: field.label,
      class: field.field_id === ctx.state.field ? 'current' : null,
    }, text.slice(start, end)));
    at = end;
  }
  parts.push(text.slice(at));
  page.replaceChildren(...parts);
}

// -- Fields of this document -------------------------------------------------

function drawFields(ctx, filename) {
  const { state } = ctx;
  const row = state.rows.find((r) => r.filename === filename);
  if (!state.fields.length) {
    return el('p', { class: 'muted pad' }, 'No fields yet. Select a value in the document, such as a total or a date.');
  }
  return el('ul', { class: 'values' }, state.fields.map((field) => {
    const cell = row.cells[field.field_id];
    const input = el('input', {
      type: 'text', value: cell.value ?? '', 'aria-label': field.label, 'data-key': `value-${field.field_id}`,
      placeholder: 'Not found', autocomplete: 'off',
      onfocus: () => highlight(ctx, field.field_id),
      onchange: () => {
        if (input.value.trim() !== (cell.value ?? '')) ctx.setValue(field, filename, input.value);
      },
      onkeydown: (e) => {
        if (e.key === 'Enter') input.blur();
      },
    });
    const own = cell.status === 'typed';
    return el('li', { class: `${cell.status}${field.field_id === state.field ? ' current' : ''}` },
      el('div', { class: 'value-head' },
        el('button', { type: 'button', class: 'name', onclick: () => highlight(ctx, field.field_id, true) }, field.label),
        own && iconButton('undo', `Go back to the value that was found for ${field.label}`, () => ctx.setValue(field, filename, null)),
        iconButton('edit', `Edit ${field.label}`, () => ctx.editField(field))),
      input,
      cell.error && el('p', { class: 'error' }, cell.error),
      own && el('p', { class: 'muted' }, 'Typed by you'),
      cell.unsure && el('p', { class: 'warm' }, 'Check this one'),
      cell.status === 'found' && cell.choices.length > 1 && el('div', { class: 'choices' },
        el('span', { class: 'muted' }, 'Also here:'),
        cell.choices.slice(1).map((c) => button(c, () => ctx.setValue(field, filename, c), { class: 'chip' }))));
  }));
}

function highlight(ctx, fieldId, scroll = false) {
  ctx.state.field = fieldId;
  document.querySelectorAll('.page mark').forEach((m) => m.classList.toggle('current', m.dataset.field === fieldId));
  const mark = document.querySelector('.page mark.current');
  if (scroll && !mark) toast('That value is not in the text of this document.');
  mark?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

// -- Selecting a value -------------------------------------------------------

function watchSelection(ctx, page, picker, text, filename) {
  const { toPython } = converter(text);
  let timer;
  let last = '';

  const read = () => {
    if (!page.isConnected) {
      document.removeEventListener('selectionchange', changed);
      return;
    }
    const selection = getSelection();
    if (!selection.rangeCount || selection.isCollapsed) return;
    const range = selection.getRangeAt(0);
    if (!page.contains(range.commonAncestorContainer)) return;
    const before = document.createRange();
    before.selectNodeContents(page);
    before.setEnd(range.startContainer, range.startOffset);
    let start = before.toString().length;
    let end = start + range.toString().length;
    [start, end] = wholeWords(text, start, end);
    const value = text.slice(start, end);
    const id = `${start}:${end}`;
    if (!value || id === last) return;
    last = id;
    if (value.includes('\n')) {
      picker.replaceChildren(el('p', { class: 'muted' }, 'Select a value that sits on one line.'));
      return;
    }
    drawPicker(ctx, picker, { file: filename, value, position: toPython(start) }, () => {
      last = '';
      getSelection().removeAllRanges();
    });
  };
  const changed = () => {
    clearTimeout(timer);
    timer = setTimeout(read, 350);
  };
  document.addEventListener('selectionchange', changed);
}

/** Grow a selection to whole words, so a slip of the mouse does not cut a number short. */
function wholeWords(text, start, end) {
  while (start < end && /\s/.test(text[start])) start += 1;
  while (end > start && /\s/.test(text[end - 1])) end -= 1;
  while (start > 0 && start < end && /[^\s:]/.test(text[start - 1]) && text[start] !== ':') start -= 1;
  while (end < text.length && end > start && /\S/.test(text[end])) end += 1;
  while (end > start && /[,;:]/.test(text[end - 1])) end -= 1;
  return [start, end];
}

async function drawPicker(ctx, picker, pick, done) {
  const { state } = ctx;
  let fieldId = '';
  const name = el('input', { type: 'text', 'aria-label': 'Field name', placeholder: 'Name this field', required: true, autocomplete: 'off' });
  const result = el('div', { class: 'preview', 'aria-live': 'polite' });
  const save = button('Add field', null, { type: 'submit', class: 'btn primary' });
  const close = () => {
    picker.replaceChildren();
    done();
  };

  const look = async () => {
    result.replaceChildren(el('p', { class: 'muted' }, 'Looking in the other documents…'));
    const seen = await attempt(() => api.previewField(state.id, { ...pick, field_id: fieldId || undefined }));
    if (!seen || !picker.contains(result)) return;
    if (!fieldId && !name.value) name.value = seen.label;
    const found = seen.rows.filter((r) => r.status !== 'missing');
    const others = seen.rows.filter((r) => r.filename !== pick.file);
    result.replaceChildren(
      el('p', {}, others.length === 0
        ? 'Add more documents to use this field on them.'
        : found.length === 1
          ? 'Not found in the other documents. You can still add it and fill those in.'
          : `Found in ${found.length} of ${plural(seen.rows.length, 'document')}`),
      el('ul', {}, others.filter((r) => r.value).slice(0, 4).map((r) => el('li', {}, el('span', {}, r.filename), el('b', {}, r.value)))));
  };

  const choose = state.fields.length > 0 && el('select', {
    'aria-label': 'Field',
    onchange: (e) => {
      fieldId = e.target.value;
      name.hidden = Boolean(fieldId);
      name.required = !fieldId;
      save.textContent = fieldId ? 'Use this value' : 'Add field';
      look();
    },
  }, el('option', { value: '' }, 'New field'), state.fields.map((f) => el('option', { value: f.field_id }, `Correct ${f.label}`)));

  picker.replaceChildren(el('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      const field = await attempt(() => api.pickValue(state.id, { ...pick, label: name.value, field_id: fieldId || undefined }));
      if (!field) return;
      state.field = field.field_id;
      close();
      await ctx.refresh({ suggest: true });
    },
  },
  el('div', { class: 'picked' }, el('strong', {}, pick.value), iconButton('close', 'Cancel', close)),
  choose, name, result, save));
  look();
}
