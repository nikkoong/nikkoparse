/**
 * Fill the gaps: go through what is blank or doubtful, one question at a time.
 *
 * The server lists the gaps in the order to take them. `state.filling` holds
 * which one is being asked and which were skipped. Each answer is sent, the
 * table is fetched again, and the first gap that is left is asked next.
 */

import { api } from './api.js';
import { attempt, button, el, fill, plural, toast } from './dom.js';
import { occurrences } from './text.js';

const WHY = {
  several: 'There are other values like it in this document.',
  fallback: 'It was found in a less usual way.',
  disagree: 'The words around it and its place on the page point to different values.',
  scan: 'The scan is hard to read here.',
};

const touch = () => matchMedia('(pointer: coarse)').matches;

export function fillGaps(ctx) {
  const { state } = ctx;
  const bar = el('section', { class: 'ask', 'aria-label': 'Fill the gaps' });
  const live = el('p', { class: 'spoken', 'aria-live': 'polite' });
  let drawn = ''; // what the bar was last drawn for

  const layoutOf = (filename) => state.rows.find((r) => r.filename === filename)?.layout;
  const keyOf = (gap) => `${gap.field_id}:${gap.reason === 'layout' ? `layout ${layoutOf(gap.filename)}` : gap.filename}`;
  const pending = () => state.gaps.filter((gap) => !state.filling.skipped.has(keyOf(gap)));
  const fieldOf = (id) => state.fields.find((f) => f.field_id === id);
  const cellOf = (filename, id) => state.rows.find((r) => r.filename === filename).cells[id];

  /** The gap being asked about, or null when none is left. */
  function current() {
    const left = pending();
    return left.find((gap) => keyOf(gap) === state.filling.key) || left[0] || null;
  }

  /** Put the document and field of the current gap on screen. */
  function aim() {
    const gap = current();
    state.filling.key = gap && keyOf(gap);
    if (gap) {
      state.view = gap.filename;
      state.field = gap.field_id;
    }
    return gap;
  }

  function start() {
    state.filling = { skipped: new Set(), key: null, last: null, busy: false };
    drawn = '';
    move();
  }

  function stop() {
    if (!state.filling) return;
    state.filling = null;
    live.textContent = '';
    ctx.open(null);
    document.querySelector('[data-key="go-through"], [role="grid"] [tabindex="0"]')?.focus({ preventScroll: true });
    ctx.suggestAgain();
  }

  /** Show the next question and put the keyboard on it. */
  function move() {
    ctx.draw();
    window.scrollTo(0, 0);
    const target = touch()
      ? bar.querySelector('h2')
      : bar.querySelector('.ask-actions .primary') || bar.querySelector('.ask-answers button, .ask-answers input, .ask-actions button');
    target?.focus({ preventScroll: true });
    live.textContent = [leftText(), ...[...bar.querySelectorAll('h2, .ask-detail')].map((n) => n.textContent)].join(' ');
  }

  const leftText = () => {
    const left = pending().length;
    const skipped = state.gaps.length - left;
    return [left && `${left} left`, skipped && `${skipped} skipped`].filter(Boolean).join(', ').concat(left || skipped ? '.' : '');
  };

  // -- Answers ---------------------------------------------------------------

  /**
   * Send an answer and move on. `send` returns how to take it back, what to say
   * about it, and how many gaps it settles by itself if that is not one.
   */
  async function answer(send) {
    if (state.filling.busy) return;
    state.filling.busy = true;
    const gap = current();
    const key = keyOf(gap);
    const done = await attempt(async () => {
      const { undo, said, settles = 1 } = await send(gap, fieldOf(gap.field_id));
      const filled = () => state.rows.filter((r) => r.cells[gap.field_id]?.value).length;
      const [had, waiting] = [filled(), state.gaps.length];
      await ctx.load();
      // One pick can settle doubts elsewhere too
      const settled = waiting - state.gaps.length - settles;
      return { undo, said: [said(filled() - had), settled > 0 && `${settled} fewer to check.`].filter(Boolean).join(' ') };
    });
    if (!state.filling) return;
    state.filling.busy = false;
    if (!done) return;
    const last = { key, undo: done.undo };
    state.filling.last = last;
    move();
    // The message outlives Done, so it holds on to what it takes back
    toast(done.said, { label: 'Undo', run: () => takeBack(last) });
  }

  async function takeBack(last) {
    if (state.filling) state.filling.last = null;
    await last.undo();
    await ctx.load();
    if (!state.filling) {
      ctx.draw();
      return;
    }
    state.filling.key = last.key;
    move();
    toast('Undone.');
  }

  /** Teach the field with a value taken from the document. */
  const pick = (value, position) => answer(async (gap, field) => {
    // As it was, so that the pick can be taken back whole
    const was = structuredClone(field);
    const index = state.fields.indexOf(field);
    await api.pickValue(state.id, { file: gap.filename, field_id: field.field_id, value, position });
    return {
      undo: async () => {
        await api.deleteField(state.id, was.field_id);
        await api.acceptFields(state.id, [was], index);
      },
      said: (filled) => `${field.label}: ${value}.${filled > 1 ? ` ${plural(filled, 'document')} filled.` : ''}`,
    };
  });

  const type = (value) => answer(async (gap, field) => {
    await api.setValue(state.id, field.field_id, gap.filename, value);
    return {
      undo: () => api.clearValue(state.id, field.field_id, gap.filename),
      said: () => `${value} typed in for this document only, as it is not in the text.`,
    };
  });

  /**
   * The value is right. If how it was found was in doubt, it is taken as a pick,
   * which settles others like it too. A smudged scan says nothing about the rest.
   */
  async function agree() {
    const gap = current();
    const cell = cellOf(gap.filename, gap.field_id);
    if (cell.why === 'scan') {
      confirm();
      return;
    }
    const text = await attempt(() => api.fileText(state.id, gap.filename));
    if (text === undefined || current() !== gap) return;
    const place = occurrences(text, cell.value).find((o) => o.position === cell.start);
    if (place) pick(place.value, place.position);
    else confirm();
  }

  const confirm = () => answer(async (gap, field) => {
    await api.setChecked(state.id, field.field_id, [gap.filename], true);
    return {
      undo: () => api.setChecked(state.id, field.field_id, [gap.filename], false),
      said: () => `${field.label} checked.`,
    };
  });

  /** The documents that "not here" speaks for: a whole layout when the field is new to it. */
  const covered = (gap) => (gap.reason !== 'layout'
    ? [gap.filename]
    : state.rows
      .filter((r) => r.layout === layoutOf(gap.filename) && r.cells[gap.field_id].attention && !r.cells[gap.field_id].value)
      .map((r) => r.filename));

  const notHere = () => answer(async (gap, field) => {
    const filenames = covered(gap);
    const said = () => `${field.label} marked as not in ${filenames.length === 1 ? filenames[0] : `${filenames.length} documents`}.`;
    if (cellOf(gap.filename, field.field_id).value !== null) {
      // A value that is there has to be blanked, which only typing does
      await api.setValue(state.id, field.field_id, gap.filename, '');
      return { undo: () => api.clearValue(state.id, field.field_id, gap.filename), said };
    }
    await api.setChecked(state.id, field.field_id, filenames, true);
    return { undo: () => api.setChecked(state.id, field.field_id, filenames, false), said };
  });

  /** The fields that this gap's layout has yet to learn, this one included. */
  const newToLayout = (gap) => (gap.reason !== 'layout' ? [] : pending().filter((other) =>
    other.reason === 'layout' && layoutOf(other.filename) === layoutOf(gap.filename)));

  /** Says "not here" for all of them, as when invoices and bank statements share a project. */
  const noneHere = () => answer(async (gap) => {
    const each = newToLayout(gap).map((other) => [other.field_id, covered(other)]);
    const mark = async (checked) => {
      for (const [field, filenames] of each) await api.setChecked(state.id, field, filenames, checked);
    };
    await mark(true);
    return { undo: () => mark(false), said: () => `${plural(each.length, 'field')} marked as not in ${plural(gap.count, 'document')}.`, settles: each.length };
  });

  function skip() {
    state.filling.skipped.add(state.filling.key);
    move();
  }

  /** A value offered or typed: take it from the text, asking where if it is written twice. */
  async function find(value, position, places) {
    const gap = current();
    const text = await attempt(() => api.fileText(state.id, gap.filename));
    if (text === undefined || current()?.filename !== gap.filename) return;
    const found = occurrences(text, value);
    const exact = position === undefined ? null : found.find((o) => o.position === position);
    const one = exact || (found.length === 1 ? found[0] : null);
    if (one) pick(one.value, one.position);
    else if (!found.length) type(value.trim());
    else {
      fill(places,
        el('span', { class: 'muted' }, `${value.trim()} is written ${found.length} times. Which one?`),
        found.slice(0, 6).map((o) => button(o.line, () => pick(o.value, o.position), { class: 'chip' })));
      places.querySelector('button').focus();
    }
  }

  // -- The bar ---------------------------------------------------------------

  function question(gap) {
    const field = fieldOf(gap.field_id);
    const cell = cellOf(gap.filename, gap.field_id);
    const name = el('b', {}, field.label);
    const file = el('span', { class: 'ask-file' }, gap.filename);
    const act = touch() ? 'Tap' : 'Click';
    if (gap.reason === 'unsure' && cell.value !== null) {
      return {
        title: ['Is ', el('b', {}, cell.value), ' the ', name, ' in ', file, '?'],
        detail: `${cell.error || WHY[cell.why] || ''} If it is wrong, ${act.toLowerCase()} the right value.`,
        offers: cell.choices.filter((c) => c !== cell.value).map((value) => ({ value })),
      };
    }
    const many = gap.reason === 'layout' && gap.count > 1 ? `one pick fills ${gap.count} documents.` : '';
    const about = gap.reason !== 'layout'
      ? (cell.why === 'disagree' ? 'This may be blank here.' : 'It was not found.')
      : state.layouts.length > 1
        ? `It is new to this layout${many ? `, and ${many}` : '.'}`
        : many && `O${many.slice(1)}`;
    return {
      title: ['Where is ', name, ' in ', file, '?'],
      detail: `${cell.error || about} ${act} it in the document.`,
      offers: cell.guesses.map((g) => ({ value: g.value, position: g.start })),
    };
  }

  function drawBar() {
    const gap = current();
    const skipped = state.filling.skipped.size && state.gaps.length - pending().length;
    // Left alone if nothing changed, so that typing is not lost when the screen is redrawn
    const sign = JSON.stringify([gap, state.gaps.length, skipped, Boolean(state.filling.last), state.view]);
    if (sign === drawn && bar.hasChildNodes()) return bar;
    drawn = sign;

    const { last } = state.filling;
    const undo = last && button('Undo', () => attempt(() => takeBack(last)), { class: 'btn', 'data-key': 'ask-undo' });
    const done = button('Done', stop, { class: 'btn ask-done', 'data-key': 'ask-done' });
    if (!gap) {
      fill(bar,
        el('h2', { tabindex: '-1' }, skipped ? `${plural(skipped, 'thing')} skipped, nothing else to check` : 'Nothing left to check'),
        el('div', { class: 'ask-actions' },
          skipped > 0 && button('Go through skipped', () => {
            state.filling.skipped.clear();
            move();
          }),
          undo, done));
      return bar;
    }

    const { title, detail, offers } = question(gap);
    const places = el('div', { class: 'choices', role: 'group', 'aria-label': 'Places' });
    const typed = el('input', {
      type: 'text', 'aria-label': `Type the ${fieldOf(gap.field_id).label}`, placeholder: 'Or type it here', autocomplete: 'off',
      'data-key': 'ask-type', oninput: () => places.replaceChildren(),
    });
    const many = gap.reason === 'layout' ? covered(gap).length : 1;
    const blank = newToLayout(gap).length;
    const absent = many === 1 ? 'Not in this document' : state.layouts.length > 1 ? 'Not in this layout' : 'Not in these documents';
    fill(bar,
      el('div', { class: 'ask-head' },
        el('h2', { id: 'ask-question', tabindex: '-1' }, title),
        el('span', { class: 'muted' }, leftText().replace(/\.$/, ''))),
      el('p', { class: 'ask-detail muted' }, detail),
      el('form', {
        class: 'ask-answers',
        onsubmit: (e) => {
          e.preventDefault();
          if (typed.value.trim()) find(typed.value, undefined, places);
        },
      },
      offers.map(({ value, position }) =>
        button(value, () => find(value, position, places), { class: 'chip', 'aria-label': `Use ${value}` })),
      typed, places),
      el('div', { class: 'ask-actions' },
        gap.reason === 'unsure' && cellOf(gap.filename, gap.field_id).value !== null
          && button('Looks right', agree, { class: 'btn primary' }),
        button(absent, notHere),
        blank > 2 && button(`None of the ${blank} blank fields`, noneHere, { title: 'Mark every blank field as not in this layout' }),
        button('Skip', skip),
        undo, done));
    return bar;
  }

  /**
   * A value taken on the page or in the text. It is the answer, unless there is
   * no question. With `ask`, a button offers it first: a selection made by
   * keyboard or finger may still be growing.
   */
  function take(value, position, { ask = false } = {}) {
    if (!state.filling || !current()) return false;
    if (value.includes('\n')) toast('Take a value that sits on one line.');
    else if (!ask) pick(value, position);
    else {
      const places = bar.querySelector('[aria-label="Places"]');
      fill(places, button(`Use ${value}`, () => pick(value, position), { class: 'btn primary' }));
      // The bar has grown: keep what was selected on screen
      getSelection().anchorNode?.parentElement?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
    return true;
  }

  // Escape empties what is being typed, then leaves. A dialog handles its own.
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !state.filling || e.defaultPrevented || document.querySelector('dialog[open]')) return;
    const typed = bar.querySelector('input');
    if (typed?.value) {
      typed.value = '';
      typed.dispatchEvent(new Event('input'));
    } else stop();
  });
  // A key held down must not answer question after question
  bar.addEventListener('keydown', (e) => {
    if (e.repeat && e.key === 'Enter') e.preventDefault();
  });

  return { start, stop, aim, current, drawBar, take, live };
}
