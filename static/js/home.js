import { api } from './api.js';
import { ask, attempt, button, confirm, el, icon, iconButton, plural, themePicker, toast } from './dom.js';

const go = (id) => location.assign(`/project/${encodeURIComponent(id)}`);

const when = (iso) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '';

export async function showHome(app) {
  document.title = 'nikkoParse';
  const [projects, status] = await Promise.all([api.projects(), api.status()]);
  const refresh = () => showHome(app);

  const create = () =>
    ask('New project', 'Name', {
      verb: 'Create',
      hint: 'One project for each kind of document, such as “Electricity bills” or “Payslips”.',
    }, async (name) => go((await api.createProject(name)).id));

  const sample = async (e) => {
    const from = e.currentTarget;
    from.disabled = true;
    from.textContent = 'Reading the samples…';
    const project = await attempt(() => api.createSample());
    if (project) go(project.id);
    else refresh();
  };

  const card = (p) =>
    el('li', { class: 'card' },
      p.unreadable
        ? el('div', { class: 'card-main' }, el('strong', {}, p.name), el('span', { class: 'bad' }, 'project.json is damaged'))
        : el('a', { class: 'card-main', href: `/project/${encodeURIComponent(p.id)}` },
          el('strong', {}, p.name),
          el('span', {}, `${plural(p.doc_count, 'document')}, ${plural(p.field_count, 'field')}`),
          el('span', {}, when(p.created_at))),
      !p.unreadable && el('div', { class: 'card-tools' },
        iconButton('edit', `Rename ${p.name}`, () =>
          ask('Rename project', 'Name', { value: p.name }, async (name) => {
            await api.renameProject(p.id, name);
            refresh();
          })),
        iconButton('trash', `Delete ${p.name}`, async () => {
          const sure = await confirm('Delete project?',
            `“${p.name}” and the text of its ${plural(p.doc_count, 'document')} will be deleted for good. Your PDFs are not touched.`,
            'Delete');
          if (sure) {
            await attempt(() => api.deleteProject(p.id));
            await refresh();
            toast(`Deleted ${p.name}`);
          }
        })));

  const steps = [
    ['Add PDFs', 'Bills, payslips, statements: a stack of the same kind of document. Scans are fine.'],
    ['Pick the fields', 'Take the suggestions, or select a value once. It is found in the rest for you.'],
    ['Export', 'Check the table against the documents and save it for a spreadsheet.'],
  ];

  app.replaceChildren(
    el('header', { class: 'topbar' },
      el('img', { src: '/static/icon.svg', alt: '', width: 30, height: 30 }),
      el('h1', { class: 'brand' }, 'nikkoParse'),
      el('span', { class: 'grow' }),
      button([icon('plus'), 'New project'], create, { class: 'btn primary' })),
    el('main', { class: 'home' },
      !status.liteparse && el('p', { class: 'notice bad', role: 'alert' },
        'LiteParse, which reads the PDFs, is not installed. Run ./setup.sh in the nikkoParse folder, then start it again.'),
      projects.length > 0 && el('ul', { class: 'cards' }, projects.map(card)),
      projects.length === 0 && el('section', { class: 'intro' },
        el('h2', {}, 'Turn a stack of similar PDFs into a table'),
        el('ol', { class: 'steps' }, steps.map(([name, text]) => el('li', {}, el('strong', {}, name), text))),
        el('div', { class: 'actions start' },
          button('New project', create, { class: 'btn primary' }),
          button('Try it with sample bills', sample, { disabled: !status.liteparse })))),
    el('footer', { class: 'home-foot' },
      el('p', { class: 'muted' },
        `Everything stays on this computer, in ${status.data_dir}. nikkoParse keeps the text of your documents, not the PDFs.`),
      themePicker()));
}
