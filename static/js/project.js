import { api } from './api.js';
import { documents, watchDrops } from './adding.js';
import { fieldDialog, exportDialog, settingsDialog } from './dialogs.js';
import { attempt, button, el, fill, icon, iconButton, plural, themePicker, toast } from './dom.js';
import { fillGaps } from './fill.js';
import { several } from './layouts.js';
import { documentList, entry, locked } from './sidebar.js';
import { drawTable } from './table.js';
import { drawDocument } from './viewer.js';

/**
 * One project. `state` holds what the server last said; anything that changes
 * it goes through the server and then `refresh`.
 */
export async function showProject(app, id) {
  const state = {
    id,
    project: null,
    fields: [],
    rows: [],
    layouts: [],
    gaps: [], // what is left to check, in the order to take it
    filling: null, // set while the gaps are being gone through
    // How the table is being looked at, and where the keyboard was in it
    table: { sort: null, query: '', needs: false, scroll: [0, 0], cursor: { row: '', column: 0, item: 0 } },
    suggestions: [],
    view: decodeURIComponent(location.hash.slice(1)) || null, // a filename, or null for the table
    field: null, // the field being looked at in a document
    reading: [], // names of PDFs being read
  };

  const side = el('aside', { class: 'sidebar', 'aria-label': 'Documents' });
  const bar = el('header', { class: 'topbar' });
  const main = el('main', { id: 'main', tabindex: '-1' });
  const input = el('input', {
    type: 'file', accept: '.pdf,application/pdf', multiple: true, hidden: true,
    onchange: () => {
      docs.add([...input.files]);
      input.value = '';
    },
  });

  const ctx = {
    state,
    api,
    chooseFiles: () => input.click(),
    /** Fetch the project and its table again, without drawing. */
    async load() {
      const [project, results] = await Promise.all([api.project(id), api.results(id)]);
      const { fields, rows, layouts, gaps } = results;
      Object.assign(state, { project, fields, rows, layouts, gaps });
      if (state.view && !project.files.some((f) => f.filename === state.view && f.parsed)) state.view = null;
    },
    async refresh({ suggest = false, background = false } = {}) {
      await ctx.load();
      draw({ background });
      if (suggest) await ctx.suggestAgain();
    },
    async suggestAgain() {
      state.suggestions = (await attempt(() => api.suggestions(id))) || [];
      draw({ background: true });
    },
    open(filename, field = null) {
      const inside = main.contains(document.activeElement);
      state.filling = null;
      state.view = filename;
      state.field = field;
      history.replaceState(null, '', filename ? `#${encodeURIComponent(filename)}` : location.pathname);
      draw();
      // What had the keyboard is gone with the old view
      if (inside && !main.contains(document.activeElement)) main.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    },
    editField: (field) => fieldDialog(ctx, field),
    async acceptFields(fields) {
      const done = await attempt(() => api.acceptFields(id, fields));
      if (!done) return;
      const names = new Set(fields.map((f) => f.label));
      state.suggestions = state.suggestions.filter((s) => !names.has(s.label));
      await ctx.refresh();
    },
    async deleteField(field) {
      const removed = await attempt(() => api.deleteField(id, field.field_id));
      if (!removed) return;
      await ctx.refresh({ suggest: true });
      toast(`Deleted ${field.label}`, {
        label: 'Undo',
        run: async () => {
          await api.acceptFields(id, [removed.field], removed.index);
          await ctx.refresh({ suggest: true });
        },
      });
    },
    async setValue(field, filename, value) {
      await attempt(() => (value === null
        ? api.clearValue(id, field.field_id, filename)
        : api.setValue(id, field.field_id, filename, value)));
      await ctx.refresh();
    },
    async setChecked(field, filename, checked) {
      await attempt(() => api.setChecked(id, field.field_id, [filename], checked));
      await ctx.refresh();
    },
    /** A value that is there has to be blanked; a blank only has to be confirmed. */
    async notHere(field, filename) {
      const there = state.rows.find((r) => r.filename === filename).cells[field.field_id].value !== null;
      if (there) await ctx.setValue(field, filename, '');
      else await ctx.setChecked(field, filename, true);
      toast(`${field.label} marked as not in ${filename}.`, {
        label: 'Undo',
        run: () => (there ? ctx.setValue(field, filename, null) : ctx.setChecked(field, filename, false)),
      });
    },
    draw: (options) => draw(options),
  };
  ctx.fill = fillGaps(ctx);
  const docs = documents(ctx);
  const { unlock, remove } = docs;

  // -- Drawing ---------------------------------------------------------------

  let shown; // the view on screen
  const extras = el('div');
  const content = el('div');

  /** Draw everything. In the background, an open document is left alone, so that
      a selection or a half-typed value in it is not lost. */
  function draw({ background = false } = {}) {
    if (state.filling) ctx.fill.aim();
    const { project } = state;
    const good = project.files.filter((f) => f.parsed);
    document.title = `${project.name}: nikkoParse`;

    const before = document.activeElement;
    const focused = before?.dataset?.key;
    const caret = before?.selectionStart;
    bar.replaceChildren(
      el('a', { class: 'icon-btn', href: '/', 'aria-label': 'All projects', title: 'All projects' }, icon('back')),
      el('button', {
        type: 'button', class: 'title', title: 'Project settings', 'data-key': 'settings', onclick: () => settingsDialog(ctx),
      }, el('h1', {}, project.name), icon('more')),
      el('span', { class: 'grow' }),
      button([icon('plus'), el('span', {}, 'Add PDFs')], ctx.chooseFiles, { 'aria-label': 'Add PDFs' }),
      button([icon('export'), el('span', {}, 'Export')], () => exportDialog(ctx), {
        class: 'btn primary', 'aria-label': 'Export', disabled: !state.fields.length || !good.length,
      }));

    fill(side,
      el('div', { class: 'side-list' }, entry(ctx, 'All documents', null, 'table'), documentList(ctx, docs)),
      el('div', { class: 'side-foot' }, themePicker()));

    // A copy of the PDF that has turned up since the document was opened shows its pages
    const open = project.files.find((f) => f.filename === state.view);
    const showing = open && `${open.filename}/${open.added_at}/${open.has_pdf}`;
    const failed = project.files.filter((f) => !f.parsed);
    const option = (f) => el('option', { value: f.filename, selected: f.filename === state.view }, f.filename);
    main.classList.toggle('filling', Boolean(state.filling));
    document.body.classList.toggle('asking', Boolean(state.filling));
    fill(extras,
      el('div', { class: 'narrow-only switcher' },
        el('select', { 'aria-label': 'Show', 'data-key': 'switcher', onchange: (e) => ctx.open(e.target.value || null) },
          el('option', { value: '', selected: !state.view }, 'All documents'),
          several(state)
            ? state.layouts.map((one) => el('optgroup', { label: one.name }, good.filter((f) => f.layout === one.id).map(option)))
            : good.map(option)),
        failed.length > 0 && el('ul', { class: 'troubles' }, failed.map((f) =>
          el('li', {}, el('span', {}, `${f.filename}: ${f.error}`),
            locked(f) && button('Unlock', () => unlock(f)),
            iconButton('trash', `Remove ${f.filename}`, () => remove(f)))))),
      state.reading.length > 0 && el('p', { class: 'notice', role: 'status' }, el('i', { class: 'spinner' }),
        `Reading ${plural(state.reading.length, 'document')}. Scans take longer.`));
    if (!(background && showing && shown === showing)) {
      shown = showing;
      fill(content,
        state.view ? drawDocument(ctx) : drawTable(ctx),
        state.view && el('div', { class: 'narrow-only tools' },
          button('Remove this document', () => remove(open), { class: 'link' })));
    }
    fill(main, extras, state.filling && ctx.fill.drawBar(), content, ctx.fill.live);

    const again = focused && document.querySelector(`[data-key="${CSS.escape(focused)}"]`);
    if (again && again !== document.activeElement) {
      again.focus({ preventScroll: true });
      if (typeof caret === 'number') again.setSelectionRange(caret, caret);
    }
  }

  watchDrops(docs.add);
  state.project = await api.project(id);
  const skip = button('Skip the list of documents', () => {
    (main.querySelector('[data-key="go-through"], [data-key="ask-type"], [role="grid"] [tabindex="0"], .view-box') || main).focus();
  }, { class: 'btn skip' });
  app.replaceChildren(skip, bar, side, main, input);
  app.className = 'project';
  await ctx.refresh({ suggest: true });
}
