import { api } from './api.js';
import { attempt, button, dialog, el, icon, iconButton, plural, toast } from './dom.js';

const TYPES = { text: 'Text', money: 'Money', number: 'Number', percent: 'Percent', date: 'Date', date_range: 'Date range' };

/** Name, type and patterns of a field, with what the patterns find as they are edited. */
export function fieldDialog(ctx, field) {
  const { state } = ctx;
  const index = state.fields.findIndex((f) => f.field_id === field.field_id);
  const start = field.regex_patterns.map((p) => p.pattern).join('\n');

  const close = dialog('Edit field', () => {
    const label = el('input', { type: 'text', value: field.label, required: true, autofocus: true, autocomplete: 'off' });
    const type = el('select', {}, Object.entries(TYPES).map(([k, v]) => el('option', { value: k, selected: k === field.value_type }, v)));
    const patterns = el('textarea', { rows: 4, spellcheck: 'false', class: 'code', value: start });
    const results = el('div', { class: 'preview', 'aria-live': 'polite' });
    const error = el('p', { class: 'error', role: 'alert' });
    const lines = () => patterns.value.split('\n').map((s) => s.trim()).filter(Boolean);
    // A pattern left as it was keeps its kind, so later corrections can still improve it
    const built = () => lines().map((p) => field.regex_patterns.find((old) => old.pattern === p) || { type: 'custom', pattern: p });

    let timer;
    const test = async () => {
      if (!lines().length) {
        results.replaceChildren(el('p', { class: 'muted' }, 'With no pattern, only values you pick or type are used.'));
        error.textContent = '';
        return;
      }
      try {
        const rows = await api.tryPatterns(state.id, built());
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
    patterns.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(test, 400);
    });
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
        if (patterns.value !== start) change.regex_patterns = built();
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
      el('p', { class: 'muted' }, 'Regular expressions, one to a line. They are tried from the top, and the first group is the value.'),
      patterns),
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

export function aiDialog(ctx) {
  const { state } = ctx;
  const close = dialog('Ask an AI for patterns', () => {
    const reply = el('textarea', { rows: 6, class: 'code', spellcheck: 'false', placeholder: '{"fields": [ … ]}' });
    const error = el('p', { class: 'error', role: 'alert' });
    return [
      el('p', {}, 'For documents that are hard to match, an AI assistant can write the patterns. nikkoParse never contacts one: you copy the question, and paste back the answer.'),
      el('p', { class: 'notice bad' }, 'The question contains the text of up to three of your documents, including any names, addresses and account numbers. Whoever runs the assistant will receive it.'),
      button('Copy the question', async () => {
        const prompt = await attempt(() => api.aiPrompt(state.id));
        if (!prompt) return;
        try {
          await navigator.clipboard.writeText(prompt);
          toast('Copied.');
        } catch {
          toast('The browser did not allow copying.');
        }
      }),
      el('label', { class: 'form' }, 'Paste the answer', reply),
      error,
      el('div', { class: 'actions' }, button('Cancel', () => close()), button('Use these patterns', async () => {
        try {
          const { added, updated } = await api.aiReply(state.id, reply.value);
          close();
          await ctx.refresh({ suggest: true });
          toast([added && `Added ${plural(added, 'field')}.`, updated && `Updated ${plural(updated, 'field')}.`].filter(Boolean).join(' '));
        } catch (problem) {
          error.textContent = problem.message;
        }
      }, { class: 'btn primary' })),
    ];
  }, { wide: true });
}
