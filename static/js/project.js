import { api } from './api.js';
import { fieldDialog, aiDialog, exportDialog } from './dialogs.js';
import { ask, attempt, button, confirm, el, fill, icon, iconButton, plural, themePicker, toast } from './dom.js';
import { drawTable } from './table.js';
import { drawDocument } from './viewer.js';

const AT_ONCE = 2; // PDFs read at the same time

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
    suggestions: [],
    view: decodeURIComponent(location.hash.slice(1)) || null, // a filename, or null for the table
    field: null, // the field being looked at in a document
    reading: [], // names of PDFs being read
    held: new Map(), // PDFs that failed, so a password can be tried on them
  };

  const side = el('aside', { class: 'sidebar', 'aria-label': 'Documents' });
  const bar = el('header', { class: 'topbar' });
  const main = el('main', { id: 'main', tabindex: '-1' });
  const input = el('input', {
    type: 'file', accept: '.pdf,application/pdf', multiple: true, hidden: true,
    onchange: () => {
      add([...input.files]);
      input.value = '';
    },
  });

  const ctx = {
    state,
    api,
    chooseFiles: () => input.click(),
    async refresh({ suggest = false, background = false } = {}) {
      const [project, results] = await Promise.all([api.project(id), api.results(id)]);
      Object.assign(state, { project, fields: results.fields, rows: results.rows });
      if (state.view && !project.files.some((f) => f.filename === state.view && f.parsed)) state.view = null;
      draw({ background });
      if (suggest) {
        state.suggestions = (await attempt(() => api.suggestions(id))) || [];
        draw({ background: true });
      }
    },
    open(filename, field = null) {
      state.view = filename;
      state.field = field;
      history.replaceState(null, '', filename ? `#${encodeURIComponent(filename)}` : location.pathname);
      draw();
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
  };

  // -- Reading PDFs ----------------------------------------------------------

  async function add(files) {
    const pdfs = files.filter((f) => /\.pdf$/i.test(f.name));
    if (!pdfs.length) {
      if (files.length) toast('Only PDFs can be added.');
      return;
    }
    const queue = [...pdfs];
    const tally = { added: 0, skipped: 0, failed: 0 };
    state.reading.push(...pdfs.map((f) => f.name));
    draw({ background: true });
    const work = async () => {
      for (let file = queue.shift(); file; file = queue.shift()) {
        try {
          const result = await api.addFile(id, file);
          if (result.skipped) tally.skipped += 1;
          else if (result.parsed) tally.added += 1;
          else {
            tally.failed += 1;
            state.held.set(result.filename, file);
          }
        } catch (error) {
          tally.failed += 1;
          tally.message = error.message;
        }
        state.reading.splice(state.reading.indexOf(file.name), 1);
        state.project = (await attempt(() => api.project(id))) || state.project;
        draw({ background: true });
      }
    };
    await Promise.all(Array.from({ length: AT_ONCE }, work));
    await ctx.refresh({ suggest: true, background: true });
    const said = [
      tally.added && `Added ${plural(tally.added, 'document')}.`,
      tally.skipped && `${plural(tally.skipped, 'was', 'were')} already here.`,
      tally.failed && (tally.message || `${tally.failed} could not be read.`),
    ];
    toast(said.filter(Boolean).join(' '));
  }

  const unlock = (file) => {
    const pdf = state.held.get(file.filename);
    if (!pdf) {
      toast('Add the PDF again to enter its password.');
      return;
    }
    ask(`Unlock ${file.filename}`, 'Password', { verb: 'Unlock', type: 'password', hint: 'Used once to read the PDF, and not saved.' },
      async (password) => {
        const result = await api.addFile(id, pdf, password);
        if (!result.parsed && /password/.test(result.error)) throw new Error('That password did not work.');
        await ctx.refresh({ suggest: true });
        if (!result.parsed) toast(result.error);
      });
  };

  const remove = async (file) => {
    if (file.parsed) {
      const sure = await confirm('Remove document?',
        `${file.filename} and any corrections you made to its values will be removed from this project. The PDF itself is not touched.`,
        'Remove');
      if (!sure) return;
    }
    await attempt(() => api.removeFile(id, file.filename));
    await ctx.refresh({ suggest: true });
  };

  // -- Drawing ---------------------------------------------------------------

  let shown; // the view on screen

  /** Draw everything. In the background, an open document is left alone, so that
      a selection or a half-typed value in it is not lost. */
  function draw({ background = false } = {}) {
    const { project } = state;
    const good = project.files.filter((f) => f.parsed);
    document.title = `${project.name}: nikkoParse`;

    const focused = document.activeElement?.dataset?.key;
    bar.replaceChildren(
      el('a', { class: 'icon-btn', href: '/', 'aria-label': 'All projects', title: 'All projects' }, icon('back')),
      el('button', {
        type: 'button', class: 'title', title: 'Rename',
        onclick: () => ask('Rename project', 'Name', { value: project.name }, async (name) => {
          await api.renameProject(id, name);
          await ctx.refresh();
        }),
      }, el('h1', {}, project.name)),
      el('span', { class: 'grow' }),
      button([icon('plus'), el('span', {}, 'Add PDFs')], ctx.chooseFiles, { 'aria-label': 'Add PDFs' }),
      button([icon('export'), el('span', {}, 'Export')], () => exportDialog(ctx), {
        class: 'btn primary', 'aria-label': 'Export', disabled: !state.fields.length || !good.length,
      }));

    const entry = (name, filename, sign) =>
      el('button', {
        type: 'button', class: 'entry', 'data-key': `entry-${filename || ''}`,
        'aria-current': state.view === filename ? 'true' : null,
        onclick: () => ctx.open(filename),
      }, icon(sign), el('span', {}, name));

    side.replaceChildren(
      el('div', { class: 'side-list' },
        entry('All documents', null, 'table'),
        el('h2', {}, 'Documents'),
        el('ul', {}, project.files.map((f) =>
          el('li', { class: f.parsed ? 'file' : 'file failed' },
            f.parsed
              ? entry(f.filename, f.filename, 'doc')
              : el('div', { class: 'entry' }, icon(/password/.test(f.error) ? 'lock' : 'warn'),
                el('span', {}, f.filename, el('small', {}, f.error || 'Could not be read'))),
            /password/.test(f.error || '') && button('Unlock', () => unlock(f), { class: 'btn small' }),
            iconButton('trash', `Remove ${f.filename}`, () => remove(f)))),
        state.reading.map((name) => el('li', { class: 'file reading' }, el('div', { class: 'entry' }, el('i', { class: 'spinner' }), el('span', {}, name))))),
      ),
      el('div', { class: 'side-foot' },
        button('Ask an AI for patterns…', () => aiDialog(ctx), { class: 'link', disabled: !good.length }),
        themePicker()));

    if (background && state.view && shown === state.view) return;
    shown = state.view;
    const failed = project.files.filter((f) => !f.parsed);
    fill(main,
      el('div', { class: 'narrow-only switcher' },
        el('select', { 'aria-label': 'Show', onchange: (e) => ctx.open(e.target.value || null) },
          el('option', { value: '', selected: !state.view }, 'All documents'),
          good.map((f) => el('option', { value: f.filename, selected: f.filename === state.view }, f.filename))),
        failed.length > 0 && el('ul', { class: 'troubles' }, failed.map((f) =>
          el('li', {}, el('span', {}, `${f.filename}: ${f.error}`),
            /password/.test(f.error || '') && button('Unlock', () => unlock(f)),
            iconButton('trash', `Remove ${f.filename}`, () => remove(f)))))),
      state.reading.length > 0 && el('p', { class: 'notice', role: 'status' }, el('i', { class: 'spinner' }),
        `Reading ${plural(state.reading.length, 'document')}. Scans take longer.`),
      state.view ? drawDocument(ctx) : drawTable(ctx),
      good.length > 0 && el('div', { class: 'narrow-only tools' },
        state.view
          ? button('Remove this document', () => remove(good.find((f) => f.filename === state.view)), { class: 'link' })
          : button('Ask an AI for patterns…', () => aiDialog(ctx), { class: 'link' })));

    if (focused) document.querySelector(`[data-key="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  }

  // -- Dropping files anywhere -----------------------------------------------

  const carries = (e) => e.dataTransfer?.types.includes('Files');
  window.addEventListener('dragover', (e) => {
    if (!carries(e)) return;
    e.preventDefault();
    document.body.classList.add('dropping');
  });
  window.addEventListener('dragleave', (e) => {
    if (!e.relatedTarget) document.body.classList.remove('dropping');
  });
  window.addEventListener('drop', (e) => {
    if (!carries(e)) return;
    e.preventDefault();
    document.body.classList.remove('dropping');
    add([...e.dataTransfer.files]);
  });

  state.project = await api.project(id);
  app.replaceChildren(bar, side, main, input);
  app.className = 'project';
  await ctx.refresh({ suggest: true });
}
