/** Adding PDFs, unlocking them and taking them out again. */

import { api } from './api.js';
import { ask, attempt, confirm, plural, toast } from './dom.js';

const AT_ONCE = 2; // PDFs read at the same time

/** What to tell the user about some PDFs that were sent. `results` is [{name, result}]. */
function report(results) {
  const of = (outcome) => results.filter((r) => r.result.outcome === outcome);
  const [added, renamed, duplicate, completed, failed] =
    ['added', 'renamed', 'duplicate', 'completed', 'failed'].map(of);
  const count = added.length + renamed.length;
  return [
    count && `Added ${plural(count, 'document')}.`,
    renamed.length === 1
      ? `A different ${renamed[0].name} was already here, so this one is kept as ${renamed[0].result.filename}.`
      : renamed.length && `${renamed.length} had names that were taken and were numbered.`,
    duplicate.length === 1
      ? `${duplicate[0].name} is already here${duplicate[0].result.same_as === duplicate[0].name ? '' : ` as ${duplicate[0].result.same_as}`}.`
      : duplicate.length && `${duplicate.length} were already here.`,
    completed.length === 1
      ? `The pages of ${completed[0].result.filename} can be shown now.`
      : completed.length && `The pages of ${completed.length} documents can be shown now.`,
    failed.length === 1
      ? `${failed[0].name} could not be read.`
      : failed.length && `${failed.length} could not be read.`,
  ].filter(Boolean).join(' ');
}

export function documents(ctx) {
  const { state } = ctx;
  const held = new Map(); // PDFs that failed, so a password can be tried on them

  async function add(files) {
    const pdfs = files.filter((f) => /\.pdf$/i.test(f.name));
    if (!pdfs.length) {
      if (files.length) toast('Only PDFs can be added.');
      return;
    }
    const queue = [...pdfs];
    const results = [];
    let trouble = '';
    state.reading.push(...pdfs.map((f) => f.name));
    ctx.draw({ background: true });
    const work = async () => {
      for (let file = queue.shift(); file; file = queue.shift()) {
        try {
          const result = await api.addFile(state.id, file);
          results.push({ name: file.name, result });
          if (result.outcome === 'failed') held.set(result.filename, file);
        } catch (error) {
          trouble = error.message;
        }
        state.reading.splice(state.reading.indexOf(file.name), 1);
        state.project = (await attempt(() => api.project(state.id))) || state.project;
        ctx.draw({ background: true });
      }
    };
    await Promise.all(Array.from({ length: AT_ONCE }, work));
    await ctx.refresh({ suggest: true, background: true });
    toast([report(results), trouble].filter(Boolean).join(' '));
  }

  const unlock = (file) => {
    const pdf = held.get(file.filename);
    if (!pdf) {
      toast('Add the PDF again to enter its password.');
      return;
    }
    ask(`Unlock ${file.filename}`, 'Password', { verb: 'Unlock', type: 'password', hint: 'Used once to read the PDF, and not saved.' },
      async (password) => {
        const result = await api.addFile(state.id, pdf, password);
        if (result.outcome === 'failed' && /password/.test(result.error)) throw new Error('That password did not work.');
        await ctx.refresh({ suggest: true });
        toast(result.outcome === 'failed' ? result.error : report([{ name: file.filename, result }]));
      });
  };

  const remove = async (file) => {
    if (file.parsed) {
      const sure = await confirm('Remove document?',
        `${file.filename} and any corrections you made to its values will be removed from this project, with any copy kept here. Your own PDF is not touched.`,
        'Remove');
      if (!sure) return;
    }
    await attempt(() => api.removeFile(state.id, file.filename));
    await ctx.refresh({ suggest: true });
  };

  return { add, unlock, remove };
}

/** Let PDFs be dropped anywhere in the window. */
export function watchDrops(add) {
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
}
