import { api } from './api.js';
import { ask, attempt, button, el, icon, iconButton, plural, toast } from './dom.js';
import { drawFields } from './inspector.js';
import { layoutDialog, layoutSelect, several } from './layouts.js';
import { pageView } from './page.js';
import { converter, occurrences, trimmed, wholeWords } from './text.js';

const VIEW = 'nikkoparse-view';
const ZOOMS = {
  Fit: { size: 100, style: 'zoom-fit' },
  '150%': { size: 150, style: 'zoom-150' },
  '200%': { size: 200, style: 'zoom-200' },
};

const loaded = new Map(); // what was fetched for a document
let shown = null; // { key, pages }: the pictures on screen, kept so that redraws do not reload them
let zoom = 'Fit';

function preferredView() {
  try {
    return localStorage.getItem(VIEW) || 'page';
  } catch {
    return 'page';
  }
}

function rememberView(view) {
  try {
    localStorage.setItem(VIEW, view);
  } catch {
    // storage is blocked: the choice lasts until the next document
  }
}

/** One document: its pages or text, with the values marked, beside the list of fields. */
export function drawDocument(ctx) {
  const { state } = ctx;
  const filename = state.view;
  const file = state.project.files.find((f) => f.filename === filename);
  const key = `${state.id}/${filename}/${file?.added_at}/${file?.has_pdf}`;
  // Taken before anything moves: where this document was scrolled to, if it is being redrawn
  const before = document.querySelector(`.reader[data-doc="${CSS.escape(key)}"] .view-box`);
  const scrolled = before && { top: before.scrollTop, left: before.scrollLeft, text: before.matches('.page') };

  const picker = el('div', { class: 'picker' });
  const byHand = () =>
    ask('Add a field', 'Name', { verb: 'Add', hint: 'An empty column. Type its values, or select them in the documents.' },
      async (label) => {
        const [field] = await api.acceptFields(state.id, [{ label }]);
        state.field = field.field_id;
        await ctx.refresh();
      });
  const inspector = el('aside', { class: 'inspector', 'aria-label': 'Values in this document' },
    picker,
    several(state) && el('div', { class: 'layout-row' },
      el('span', { class: 'muted', 'aria-hidden': 'true' }, 'Layout'),
      layoutSelect(ctx, filename),
      iconButton('edit', 'Rename or merge this layout',
        () => layoutDialog(ctx, state.layouts.find((one) => one.id === file.layout)), { 'data-key': 'layout-edit' })),
    drawFields(ctx, filename),
    el('div', { class: 'pad' }, button('Add an empty field', byHand, { class: 'link' })));
  const paper = el('section', { class: 'paper' }, el('div', { class: 'page', role: 'status' }, 'Opening…'));
  const reader = el('div', { class: 'reader', 'data-doc': key }, paper, inspector);
  reader.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') picker.querySelector('.picked button')?.click();
  });

  const show = (data) => showDocument(ctx, { key, filename, file, paper, picker, ...data }, scrolled);
  if (loaded.has(key)) show(loaded.get(key));
  else {
    attempt(() => Promise.all([api.fileText(state.id, filename), api.filePages(state.id, filename)])).then((got) => {
      if (got === undefined) return;
      const [text, info] = got;
      loaded.set(key, { text, info });
      if (reader.isConnected) show(loaded.get(key));
    });
  }
  return reader;
}

/** Put the pages or the text in place, with the switch between them. */
function showDocument(ctx, doc, scrolled) {
  const { state } = ctx;
  const { key, filename, file, paper, picker, text, info } = doc;
  const view = info.has_images ? preferredView() : 'text';
  const row = state.rows.find((r) => r.filename === filename);
  const coarse = matchMedia('(pointer: coarse)').matches;
  let box;

  if (view === 'page') {
    if (shown?.key !== key) {
      const current = { key };
      current.pages = pageView({ ...info, text, ...converter(text) }, {
        label: filename,
        src: (n) => api.pageUrl(state.id, filename, n),
        onPick: (start, end) => current.onPick(start, end),
      });
      shown = current;
    }
    // The pictures outlive a redraw, but the picker they report to does not
    shown.onPick = async (first, last) => {
      const { toJs, toPython } = converter(text);
      const [start, end] = trimmed(text, toJs(first), toJs(last));
      const value = text.slice(start, end);
      const position = toPython(start);
      if (ctx.fill.take(value, position)) return;
      await choose(ctx, picker, value, { file: filename, value, position }, shown.pages.clear);
      reveal(picker, shown.pages.box.querySelector('.picked'));
    };
    shown.pages.clear();
    shown.pages.outline(marksOf(ctx, row, text), state.field);
    box = shown.pages.box;
    applyZoom(box);
  } else {
    box = el('pre', { class: 'page view-box', tabindex: '0', 'aria-label': `Text of ${filename}` });
    fillPage(ctx, box, text, row);
    watchSelection(ctx, box, picker, text, filename);
  }

  const redraw = () => {
    picker.replaceChildren();
    showDocument(ctx, doc);
    paper.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });
  };
  const hint = view === 'text' ? 'Select a value to make it a field, or to correct one.'
    : coarse ? 'Tap a value. To take several words, press and hold, then drag.'
      : 'Click a value, or drag across several words.';
  paper.replaceChildren(
    el('div', { class: 'view-bar' },
      // While filling gaps, the question above says what to do
      el('p', { class: 'muted' }, state.filling ? '' : hint),
      view === 'page' && segmented('Zoom', Object.keys(ZOOMS).map((name) => [name, name]), zoom, (name) => {
        const grown = ZOOMS[name].size / ZOOMS[zoom].size;
        const top = box.scrollTop * grown;
        zoom = name;
        applyZoom(box);
        box.scrollTop = top;
        box.querySelector('.current')?.scrollIntoView({ block: 'center', inline: 'nearest' });
      }),
      info.has_images && segmented('Show', [['page', 'Page'], ['text', 'Text']], view, (name) => {
        rememberView(name);
        redraw();
      })),
    ...(info.has_images ? [] : [el('p', { class: 'muted' }, file.has_pdf
      ? 'Where words sit on this page is not known, so only its text is shown.'
      : state.project.keep_pdfs
        ? 'Add this PDF again to see its page here.'
        : 'This project does not keep PDFs, so only the text is shown.')]),
    box);

  requestAnimationFrame(() => {
    const mark = state.field && box.querySelector(`[data-field="${CSS.escape(state.field)}"]`);
    if (scrolled && scrolled.text === (view === 'text')) {
      box.scrollTo(scrolled.left, scrolled.top);
      mark?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    } else mark?.scrollIntoView({ block: 'center', inline: 'nearest' });
  });
}

const applyZoom = (box) => {
  for (const { style } of Object.values(ZOOMS)) box.classList.toggle(style, style === ZOOMS[zoom].style);
};

/** A row of buttons of which one is chosen. */
function segmented(label, options, chosen, pick) {
  const group = el('div', { class: 'segmented', role: 'group', 'aria-label': label });
  group.append(...options.map(([value, name]) => {
    const choice = button(name, () => {
      for (const other of group.children) other.setAttribute('aria-pressed', String(other === choice));
      pick(value);
    }, { class: null, 'aria-pressed': String(value === chosen) });
    return choice;
  }));
  return group;
}

/** Offer what was taken to the picker, or say why it cannot be used. */
function choose(ctx, picker, value, pick, done) {
  if (value.includes('\n')) picker.replaceChildren(el('p', { class: 'muted' }, 'Select a value that sits on one line.'));
  else return drawPicker(ctx, picker, pick, done);
  return undefined;
}

/** Where the picker lies over the page, move the chosen value out from under it. */
function reveal(picker, node) {
  if (!node || getComputedStyle(picker).position !== 'fixed') return;
  const hidden = node.getBoundingClientRect().bottom + 12 - picker.getBoundingClientRect().top;
  if (hidden > 0) scrollBy({ top: hidden });
}

/** What to outline: the values found in this document, and any offered as the answer to a gap. */
function marksOf(ctx, row, text) {
  const { state } = ctx;
  const found = state.fields.flatMap((field) => {
    const cell = row?.cells[field.field_id];
    return cell && cell.start !== null && cell.end !== null
      ? [{ field: field.field_id, label: field.label, start: cell.start, end: cell.end }]
      : [];
  });
  const offered = (state.filling && row?.cells[state.field]?.guesses) || [];
  const { toPython } = converter(text);
  return found.concat(offered.flatMap((guess) => {
    const at = occurrences(text, guess.value).find((o) => o.position === guess.start);
    return at ? [{ field: state.field, label: 'Possible value', start: at.position, end: toPython(at.end), guess: true }] : [];
  }));
}

function fillPage(ctx, page, text, row) {
  const { toJs } = converter(text);
  const marks = marksOf(ctx, row, text)
    // The field being looked at wins if two share a value
    .sort((a, b) => a.start - b.start || (b.field === ctx.state.field) - (a.field === ctx.state.field));
  const parts = [];
  let at = 0;
  for (const mark of marks) {
    const [start, end] = [toJs(mark.start), toJs(mark.end)];
    if (start < at) continue;
    parts.push(text.slice(at, start));
    parts.push(el('mark', {
      'data-field': mark.field, title: mark.label,
      class: mark.guess ? 'guess' : mark.field === ctx.state.field ? 'current' : null,
    }, text.slice(start, end)));
    at = end;
  }
  parts.push(text.slice(at));
  page.replaceChildren(...parts);
}

// -- Selecting a value -------------------------------------------------------

function watchSelection(ctx, page, picker, text, filename) {
  const { toPython } = converter(text);
  let timer;
  let last = '';
  let pressed = false; // the mouse is still dragging

  /** `released` is set when the mouse has just let go, so the selection is complete. */
  const read = (released = false) => {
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
    if (!value) return;
    if (ctx.state.filling) {
      if (pressed) return;
      if (ctx.fill.take(value, toPython(start), { ask: !released })) return;
    }
    if (id === last) return;
    last = id;
    choose(ctx, picker, value, { file: filename, value, position: toPython(start) }, () => {
      last = '';
      getSelection().removeAllRanges();
    });
  };
  const changed = () => {
    clearTimeout(timer);
    timer = setTimeout(read, 350);
  };
  page.addEventListener('pointerdown', (e) => {
    pressed = e.pointerType === 'mouse';
  });
  page.addEventListener('pointerup', (e) => {
    if (e.pointerType !== 'mouse') return;
    pressed = false;
    if (!ctx.state.filling) return;
    clearTimeout(timer);
    // The selection settles just after the button comes up
    setTimeout(() => read(true));
  });
  document.addEventListener('selectionchange', changed);
}

/**
 * Ask what a value taken from a document is for. `pick` is {file, value, position},
 * the position being a Python character offset. `done` is called when it closes.
 * Resolves once it has shown what the other documents would give.
 */
export async function drawPicker(ctx, picker, pick, done) {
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
  await look();
}
