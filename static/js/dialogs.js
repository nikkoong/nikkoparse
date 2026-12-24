import { api } from './api.js';
import { attempt, button, dialog, el, icon, iconButton, plural, toast } from './dom.js';
import { patternEditor } from './patterns.js';

const TYPES = { text: 'Text', money: 'Money', number: 'Number', percent: 'Percent', date: 'Date', date_range: 'Date range' };

/** Name, type and patterns of a field, with what the patterns find as they are edited. */
export function fieldDialog(ctx, field) {
  const { state } = ctx;
  const index = state.fields.findIndex((f) => f.field_id === field.field_id);

  const close = dialog('Edit field', () => {
    const label = el('input', { type: 'text', value: field.label, required: true, autofocus: true, autocomplete: 'off' });
    const type = el('select', {}, Object.entries(TYPES).map(([k, v]) => el('option', { value: k, selected: k === field.value_type }, v)));
    const results = el('div', { class: 'preview', 'aria-live': 'polite' });
    const error = el('p', { class: 'error', role: 'alert' });

    let timer;
    const patterns = patternEditor(state, field, () => {
      clearTimeout(timer);
      timer = setTimeout(test, 400);
    });
    const test = async () => {
      if (!patterns.built().length) {
        results.replaceChildren(el('p', { class: 'muted' }, 'With no pattern, only values you pick or type are used.'));
        error.textContent = '';
        return;
      }
      try {
        const rows = await api.tryPatterns(state.id, patterns.built());
        error.textContent = '';
        const found = rows.filter((r) => r.value);
        results.replaceChildren(
          el('p', {}, `Finds a value in ${found.length} of ${plural(rows.length, 'document')}`),
          el('ul', {}, rows.slice(0, 6).map((r) => el('li', {}, el('span', {}, r.filename), el('b', {}, r.value || '–')))));
      } catch (problem) {
        results.replaceChildren();
        error.textContent = problem.message;
      }
    };
    test();

    const move = (to) => async () => {
      await attempt(() => api.updateField(state.id, field.field_id, { index: to }));
      close();
      await ctx.refresh();
    };

    return el('form', {
      class: 'form',
      onsubmit: async (e) => {
        e.preventDefault();
        const change = { label: label.value };
        if (type.value !== field.value_type) change.value_type = type.value;
        if (patterns.changed()) change.regex_patterns = patterns.built();
        try {
          await api.updateField(state.id, field.field_id, change);
        } catch (problem) {
          error.textContent = problem.message;
          return;
        }
        close();
        await ctx.refresh();
      },
    },
    el('div', { class: 'pair' }, el('label', {}, 'Name', label), el('label', {}, 'Type', type)),
    results,
    el('details', {},
      el('summary', {}, 'Patterns'),
      el('div', { class: 'form' },
        el('p', { class: 'muted' }, 'Regular expressions, one to a line. They are tried from the top, and the first group is the value.'),
        patterns.nodes)),
    error,
    el('div', { class: 'actions' },
      iconButton('left', 'Move left', move(index - 1), { disabled: index === 0 }),
      iconButton('right', 'Move right', move(index + 1), { disabled: index === state.fields.length - 1 }),
      iconButton('trash', 'Delete field', () => {
        close();
        ctx.deleteField(field);
      }),
      el('span', { class: 'grow' }),
      button('Cancel', () => close()),
      button('Save', null, { type: 'submit', class: 'btn primary' })));
  }, { wide: true });
}

/** The project's name, and whether it keeps copies of the PDFs. */
export function settingsDialog(ctx) {
  const { state } = ctx;
  const { project } = state;
  const close = dialog('Project settings', () => {
    const name = el('input', { type: 'text', value: project.name, required: true, autofocus: true, autocomplete: 'off' });
    const keep = el('input', { type: 'checkbox', checked: project.keep_pdfs });
    const error = el('p', { class: 'error', role: 'alert' });
    return el('form', {
      class: 'form',
      onsubmit: async (e) => {
        e.preventDefault();
        try {
          await api.changeProject(state.id, { name: name.value, keep_pdfs: keep.checked });
        } catch (problem) {
          error.textContent = problem.message;
          return;
        }
        close();
        await ctx.refresh();
        if (project.keep_pdfs && !keep.checked) toast('The copies of the PDFs have been deleted.');
      },
    },
    el('label', {}, 'Name', name),
    el('label', { class: 'check' }, keep,
      el('span', {}, 'Keep copies of the PDFs', el('small', {},
        'They are used to show the pages, and are not encrypted. Turning this off deletes this project’s copies and page pictures. '
        + 'Text and values stay, and your own files are not touched.'))),
    error,
    el('div', { class: 'actions' }, button('Cancel', () => close()), button('Save', null, { type: 'submit', class: 'btn primary' })));
  });
}

export function exportDialog(ctx) {
  const { state } = ctx;
  const close = dialog('Export', () => {
    const tidy = el('input', { type: 'checkbox', checked: true });
    const download = (format) => () => {
      el('a', { href: api.exportUrl(state.id, format, tidy.checked), download: '' }).click();
      close();
    };
    const copy = async () => {
      const text = await attempt(() => api.exportText(state.id, 'tsv', tidy.checked));
      if (text === undefined) return;
      try {
        await navigator.clipboard.writeText(text);
        toast('Copied. Paste it into a spreadsheet.');
      } catch {
        toast('The browser did not allow copying.');
      }
      close();
    };
    const row = (name, about, onclick) =>
      el('li', {}, el('button', { type: 'button', onclick }, icon('export'), el('span', {}, el('strong', {}, name), about)));
    return [
      el('label', { class: 'check' }, tidy,
        el('span', {}, 'Plain numbers and dates', el('small', {}, '$1,234.50 becomes 1234.50, and January 14, 2026 becomes 2026-01-14'))),
      el('ul', { class: 'list' },
        row('CSV file', 'Opens in Excel, Numbers and Google Sheets', download('csv')),
        row('Copy', 'To paste straight into a spreadsheet', copy),
        row('JSON file', 'For other programs', download('json'))),
    ];
  });
}
